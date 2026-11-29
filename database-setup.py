"""One-shot privileged installation and migration of separate service identities."""
import os
import sys
from pathlib import Path
import psycopg
from psycopg import sql

sys.path.insert(0, '/app' if Path('/app/app.py').exists() else str(Path(__file__).parent/'github-registry'))
import app

def connect(database):
    return psycopg.connect(host=os.environ['DB_HOST'], dbname=database,
                           user=os.environ['DB_USER'], password=os.environ['DB_PASSWORD'], autocommit=True)

def ident(value):
    return sql.Identifier(value)

def transfer_public_ownership(admin, owner="factory_n8n"):
    with admin.transaction():
        objects=admin.execute("""SELECT c.relname,c.relkind FROM pg_class c
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='public' AND c.relkind IN ('r','p','S','v','m')
              AND (c.relkind<>'S' OR NOT EXISTS (
                  SELECT 1 FROM pg_depend d WHERE d.classid='pg_class'::regclass
                    AND d.objid=c.oid AND d.deptype IN ('a','i')
                    AND d.refclassid='pg_class'::regclass))
            ORDER BY CASE WHEN c.relkind='S' THEN 1 ELSE 0 END,c.oid""").fetchall()
        for name,kind in objects:
            keyword={'S':'SEQUENCE','v':'VIEW','m':'MATERIALIZED VIEW'}.get(kind,'TABLE')
            admin.execute(sql.SQL('ALTER '+keyword+' public.{} OWNER TO {}').format(ident(name),ident(owner)))

def main():
    with connect(os.environ['DB_NAME']) as admin:
        admin.execute("SELECT pg_advisory_lock(73452189)")
        for role, key in (('factory_n8n','N8N'), ('factory_sync','SYNC'), ('factory_registry','REGISTRY')):
            if not admin.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(role,)).fetchone():
                admin.execute(sql.SQL('CREATE ROLE {} LOGIN').format(ident(role)))
            admin.execute(sql.SQL('ALTER ROLE {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD {}')
                          .format(ident(role),sql.Literal(os.environ[f'FACTORY_{key}_DB_PASSWORD'])))
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname='factory_registry'").fetchone():
            admin.execute('CREATE DATABASE factory_registry')
        # n8n needs DDL for its own migrations. Sync receives data access only.
        admin.execute('REVOKE CREATE ON SCHEMA public FROM PUBLIC')
        admin.execute('GRANT USAGE,CREATE ON SCHEMA public TO factory_n8n')
        admin.execute('GRANT USAGE ON SCHEMA public TO factory_sync')
        transfer_public_ownership(admin)
        admin.execute('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO factory_sync')
        admin.execute('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_sync')
        admin.execute('ALTER DEFAULT PRIVILEGES FOR ROLE factory_n8n IN SCHEMA public GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO factory_sync')
        admin.execute('ALTER DEFAULT PRIVILEGES FOR ROLE factory_n8n IN SCHEMA public GRANT USAGE,SELECT ON SEQUENCES TO factory_sync')
        with connect('factory_registry') as registry:
            registry.execute('REVOKE CONNECT ON DATABASE factory_registry FROM PUBLIC')
            registry.execute('GRANT CONNECT ON DATABASE factory_registry TO factory_registry')
            registry.execute(app.DDL,prepare=False)
            registry.execute('CREATE TABLE IF NOT EXISTS factory_registry.service_migration (id bool PRIMARY KEY)')
            if not registry.execute('SELECT 1 FROM factory_registry.service_migration').fetchone():
                legacy=admin.execute("SELECT to_regnamespace('factory_registry')").fetchone()[0]
                if legacy:
                    # Copy through PostgreSQL binary COPY, preserving IDs, JSON and timestamps.
                    # A stopped application is required during the upgrade.
                    tables=admin.execute("""SELECT tablename FROM pg_tables WHERE schemaname='factory_registry'
                        ORDER BY CASE tablename WHEN 'issue_events' THEN 0 WHEN 'issue_runs' THEN 1 ELSE 2 END""").fetchall()
                    with registry.transaction():
                        registry.execute('SET session_replication_role=replica')
                        for (table,) in tables:
                            if table=='service_migration': continue
                            columns=[r[0] for r in admin.execute("""SELECT column_name FROM information_schema.columns
                                WHERE table_schema='factory_registry' AND table_name=%s ORDER BY ordinal_position""",(table,))]
                            target=sql.SQL('factory_registry.{} ({})').format(ident(table),sql.SQL(',').join(map(ident,columns)))
                            registry.execute(sql.SQL('TRUNCATE factory_registry.{} CASCADE').format(ident(table)))
                            with admin.cursor().copy(sql.SQL('COPY {} TO STDOUT (FORMAT BINARY)').format(target)) as source:
                                with registry.cursor().copy(sql.SQL('COPY {} FROM STDIN (FORMAT BINARY)').format(target)) as dest:
                                    for data in source: dest.write(data)
                        registry.execute('SET session_replication_role=origin')
                registry.execute("""SELECT setval('factory_registry.issue_events_id_seq',
                    GREATEST(COALESCE((SELECT max(id) FROM factory_registry.issue_events),0),1),
                    EXISTS(SELECT 1 FROM factory_registry.issue_events))""")
                registry.execute('INSERT INTO factory_registry.service_migration VALUES(TRUE)')
            registry.execute('REVOKE ALL ON SCHEMA public FROM PUBLIC')
            registry.execute('REVOKE ALL ON SCHEMA factory_registry FROM PUBLIC')
            registry.execute('GRANT USAGE ON SCHEMA factory_registry TO factory_registry')
            registry.execute('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA factory_registry TO factory_registry')
            registry.execute('REVOKE ALL ON factory_registry.service_migration FROM factory_registry')
            registry.execute('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA factory_registry TO factory_registry')
        if admin.execute("SELECT to_regnamespace('factory_registry')").fetchone()[0]:
            admin.execute('REVOKE ALL ON SCHEMA factory_registry FROM PUBLIC,factory_n8n,factory_sync,factory_registry')
        admin.execute(sql.SQL('REVOKE CONNECT ON DATABASE {} FROM PUBLIC').format(ident(os.environ['DB_NAME'])))
        admin.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO factory_n8n,factory_sync').format(ident(os.environ['DB_NAME'])))
    print('Service database identities and schema migration completed.')


if __name__=="__main__":
    main()
