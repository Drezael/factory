"""Claim scheduling against PostgreSQL, with GitHub and worker calls stubbed."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('factory_scheduler_app', ROOT / 'github-registry' / 'app.py')
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)

REPO = 'meine-org/backend-api'
PG_DSN = os.environ.get('FACTORY_TEST_PG_DSN')
PREREQUISITE = 'Planning issue #1 needs one completed Kanban card'


class WorkflowTest(unittest.TestCase):
    def test_blocked_start_reports_and_exits_without_polling(self):
        workflow = json.loads((ROOT / 'n8n-workflows/07-factory-github-issue-runner.json').read_text())
        nodes = {node['name']: node for node in workflow['nodes']}
        edges = workflow['connections']
        gate = 'Wartet auf Voraussetzungen?'
        self.assertEqual(edges['Neuen Worker starten']['main'][0][0]['node'], gate)
        condition, = nodes[gate]['parameters']['conditions']['conditions']
        self.assertEqual(condition['leftValue'], '={{ $json.status }}')
        self.assertEqual(condition['rightValue'], 'blocked')
        blocked, started = edges[gate]['main']
        self.assertEqual([node['node'] for node in blocked], ['Ergebnis anzeigen'])
        self.assertEqual([node['node'] for node in started], ['15 Sekunden warten'])
        self.assertNotIn('Ergebnis anzeigen', edges)


@unittest.skipUnless(PG_DSN, 'set FACTORY_TEST_PG_DSN to an isolated PostgreSQL server')
class ClaimSchedulerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from psycopg import sql

        database = 'factory_test_' + uuid4().hex
        admin = psycopg.connect(PG_DSN, autocommit=True)
        cls.addClassCleanup(admin.close)
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)))
        cls.addClassCleanup(admin.execute, sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(database)))

        def connect():
            return psycopg.connect(PG_DSN, dbname=database)

        cls.connect = staticmethod(connect)
        schema = patch.object(app, 'database', cls.connect)
        cls.addClassCleanup(schema.stop)
        schema.start()
        app.ensure_schema()
        app.ensure_schema()

    def setUp(self):
        with self.connect() as conn:
            conn.execute('TRUNCATE factory_registry.issue_events RESTART IDENTITY CASCADE')
            conn.execute('UPDATE factory_registry.runner_schedule SET slot=0')
        config = app.parse_config((ROOT / 'tests/fixtures/backend.yaml').read_text(), 'repos/backend.yaml')
        config['agent']['auto_execute'] = True
        self.config = config
        self.board = Mock()
        self.board.board = config['kanban']
        self.board.current_status.return_value = config['kanban']['columns']['development_intake']
        self.board.current_card.return_value = {'status':config['kanban']['columns']['development_intake'],
            'version':'2026-11-18T20:00:00Z','field_id':'STATUS','option_id':'INTAKE'}
        self.gh = Mock()
        self.gh.issue_comments.return_value = []
        self.gh.issue.side_effect = lambda repo, number: {
            'number': number, 'state': 'open', 'labels': [{'name': 'factory:development'}],
        }
        self.coordinator = app.COORD
        for target in (
            patch.dict(os.environ, {'FACTORY_GITHUB_AUTORUN_ENABLED': 'true'}),
            patch.object(self.coordinator.app, 'database', self.connect),
            patch.object(self.coordinator, '_configs', return_value=(self.gh, {REPO: config})),
            patch.object(self.coordinator, 'board', return_value=self.board),
            patch.object(app.lifecycle, 'quota_ready', return_value=True),
        ):
            self.addCleanup(target.stop)
            target.start()

    def enqueue(self, number, *, key=None, status='pending'):
        event = {'repository': REPO, 'issue_number': number,
                 'board_item_id': f'ITEM_{number}', 'work_type': 'development',
                 'kanban': self.config['kanban'], 'status_approval': self.board.current_card.return_value}
        with self.connect() as conn:
            return conn.execute('''INSERT INTO factory_registry.issue_events
                (event_key,repository,issue_number,issue_updated_at,payload,status)
                VALUES (%s,%s,%s,NOW(),%s::jsonb,%s) RETURNING id''',
                (key or str(number), REPO, number, json.dumps(event), status)).fetchone()[0]

    def seed_run(self, number, status, *, waiting=False, error=None, attempts=0):
        event = self.enqueue(number, status='acknowledged')
        run_id = uuid4().hex[:24]
        with self.connect() as conn:
            conn.execute('''INSERT INTO factory_registry.issue_runs
                (id,event_id,repository,issue_number,stage,status,updated_at,
                 waiting_for_prerequisites,dispatch_error,dispatch_attempts,job_id)
                VALUES (%s,%s,%s,%s,'developer',%s,NOW()-INTERVAL '3 minutes',%s,%s,%s,%s)''',
                (run_id, event, REPO, number, status, waiting, error, attempts,
                 (run_id[:20] if status == 'running' else None)))
        return run_id

    def due(self, run_id):
        with self.connect() as conn:
            conn.execute('''UPDATE factory_registry.issue_runs
                SET updated_at=NOW()-INTERVAL '3 minutes',next_dispatch_at=NOW()-INTERVAL '1 second'
                WHERE id=%s''', (run_id,))

    def test_three_preferred_groups_with_continuous_fresh_work(self):
        waiting = [self.seed_run(number, 'claimed', waiting=True) for number in (1, 2, 3)]
        running = [self.seed_run(number, 'running') for number in (4, 5, 6)]
        for number in (7, 8, 9, 10):
            self.enqueue(number)
        claimed = [self.coordinator.claim() for _ in range(9)]
        self.assertEqual({claimed[i]['run_id'] for i in (0, 3, 6)}, set(running))
        self.assertEqual([claimed[i]['issue_number'] for i in (1, 4, 7)], [7, 8, 9])
        self.assertEqual({claimed[i]['run_id'] for i in (2, 5, 8)}, set(waiting))

    def test_empty_preferred_group_falls_through(self):
        self.enqueue(1)
        first = self.coordinator.claim()
        self.assertEqual(first['issue_number'], 1)
        waiting = self.seed_run(2, 'claimed', waiting=True)
        self.assertEqual(self.coordinator.claim()['run_id'], waiting)
        recovery = self.seed_run(3, 'running')
        self.assertEqual(self.coordinator.claim()['run_id'], recovery)
        self.assertFalse(self.coordinator.claim()['claimed'])

    def test_blocked_run_retains_retry_budget_and_starts_on_next_eligible_claim(self):
        blocked = self.seed_run(2, 'claimed', attempts=3)
        task = {'kind': 'task', 'revision': 'rev-1', 'parent': 1, 'depends_on': []}
        parent = {'issue': {'number': 1}, 'status': self.board.board['columns']['in_progress']}
        self.board.all_cards.return_value = [parent]
        with patch.object(self.coordinator, '_active_revision', return_value='rev-1'), \
             patch.object(self.coordinator, '_dispatch_request', return_value={'plan_task': task, 'provider': 'codex'}), \
             patch.object(self.coordinator, 'client'), \
             patch.object(app.lifecycle, '_manager', return_value={'job_id': blocked[:20]}) as manager:
            for _ in range(9):
                result = self.coordinator.start(blocked)
                self.assertEqual(result['status'], 'blocked')
                self.assertEqual(result['reason'], PREREQUISITE)
                self.assertIsNotNone(datetime.fromisoformat(result['next_dispatch_at']).tzinfo)
            manager.assert_not_called()
            with self.connect() as conn:
                status = conn.execute('''SELECT r.status,r.waiting_for_prerequisites,r.dispatch_attempts,e.status
                    FROM factory_registry.issue_runs r JOIN factory_registry.issue_events e ON e.id=r.event_id
                    WHERE r.id=%s''', (blocked,)).fetchone()
            self.assertEqual(status, ('claimed', True, 3, 'acknowledged'))
            self.assertFalse(self.coordinator.claim()['claimed'])
            parent['status'] = self.board.board['columns']['done']
            self.due(blocked)
            self.assertEqual(self.coordinator.claim()['run_id'], blocked)
            self.assertEqual(self.coordinator.start(blocked)['status'], 'running')
            self.assertTrue(self.coordinator.start(blocked)['already_started'])
            manager.assert_called_once_with('POST', '/jobs', {'provider': 'codex'})

    def test_changed_approval_rejects_waiting_run(self):
        blocked = self.seed_run(2, 'claimed')
        ready = self.board.board['columns']['ready']
        self.coordinator._wait_for_prerequisites(blocked, PREREQUISITE, {'status': ready, 'version': 'old','field_id':None,'option_id':None})
        self.due(blocked)
        self.board.current_card.return_value = {
            'status': ready, 'version': 'new',
            'issue': {'number': 2, 'repository': {'nameWithOwner': REPO}},
        }
        self.assertEqual(self.coordinator.claim()['run_id'], blocked)
        with patch.object(self.coordinator, 'client', return_value=self.gh), \
             patch.object(self.coordinator, '_post_once'), \
             patch.object(app.lifecycle, '_manager') as manager:
            with self.assertRaisesRegex(app.RegistryError, 'approval.*changed'):
                self.coordinator.start(blocked)
        manager.assert_not_called()
        self.assertEqual(self.coordinator.read_run(blocked)['state'], 'failed')

    def test_parallel_claims_keep_single_active_run_and_atomic_rotation(self):
        for duplicate in range(5):
            self.enqueue(1, key=f'duplicate-{duplicate}')
        for number in range(2, 8):
            self.enqueue(number)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.coordinator.claim(), range(8)))
        successful = [result for result in results if result['claimed']]
        self.assertEqual(len({result['issue_number'] for result in successful}), len(successful))
        with self.connect() as conn:
            self.assertEqual(conn.execute('SELECT slot FROM factory_registry.runner_schedule').fetchall(), [(2,)])
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM factory_registry.issue_runs WHERE issue_number=1').fetchone(), (1,))

    def test_owned_and_free_sequences_migrate_transactionally(self):
        from psycopg import sql
        module_spec=importlib.util.spec_from_file_location('factory_database_setup',ROOT/'database-setup.py')
        setup=importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(setup)
        role='legacy_'+uuid4().hex
        with self.connect() as conn:
            target=conn.execute('SELECT current_user').fetchone()[0]
            conn.execute(sql.SQL('CREATE ROLE {}').format(sql.Identifier(role)))
            try:
                conn.execute(sql.SQL('GRANT USAGE,CREATE ON SCHEMA public TO {}').format(sql.Identifier(role)))
                conn.execute(sql.SQL('SET ROLE {}').format(sql.Identifier(role)))
                conn.execute('CREATE TABLE ownership_serial(id serial)')
                conn.execute('CREATE TABLE ownership_identity(id bigint GENERATED ALWAYS AS IDENTITY)')
                conn.execute('CREATE SEQUENCE ownership_free')
                conn.execute('INSERT INTO ownership_serial DEFAULT VALUES')
                conn.execute('INSERT INTO ownership_identity DEFAULT VALUES')
                conn.execute('RESET ROLE')
                raw=conn.execute("SELECT relname FROM pg_class WHERE relname LIKE 'ownership_%' ORDER BY oid").fetchall()
                self.assertLess(raw.index(('ownership_serial_id_seq',)),raw.index(('ownership_serial',)))
                setup.transfer_public_ownership(conn,target)
                setup.transfer_public_ownership(conn,target)
                owners=conn.execute("SELECT DISTINCT pg_get_userbyid(relowner) FROM pg_class WHERE relname LIKE 'ownership_%'").fetchall()
                self.assertEqual(owners,[(target,)])
                self.assertEqual(conn.execute('SELECT id FROM ownership_serial').fetchall(),[(1,)])
                self.assertEqual(conn.execute('SELECT id FROM ownership_identity').fetchall(),[(1,)])
            finally:
                conn.execute('RESET ROLE')
                conn.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                conn.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))

    def test_canonical_rework_report_survives_database_round_trip_and_supersession(self):
        sha,basis='a'*40,'b'*40
        report=self.coordinator._rework_report(99,sha,basis,'c'*32,
            [{'title':'Canonical finding','detail':'Repair the pinned scope','path':'app.py'}],177)
        track={'branch':'factory/42','base_branch':'main','pr_number':99,'head_sha':sha,
               'reviewed_sha':sha,'reviewed_basis':basis,'review_verdict':'fail',
               'retry_count':1,'rework_report':report}
        self.coordinator._save_track(REPO,42,track)
        app.ensure_schema()
        stored=self.coordinator._track(REPO,42)
        self.assertEqual(stored['rework_report'],report)
        self.assertEqual(stored['review_verdict'],'fail')
        pull={'head':{'sha':sha}}
        with patch.object(self.coordinator,'_pull_basis',return_value=basis):
            findings,approval=self.coordinator._approved_rework(self.gh,REPO,stored,pull,sha,{'revision':'c'*32})
        self.assertEqual(findings,report['findings'])
        self.assertEqual(approval['report_digest'],report['report_digest'])
        track.update(head_sha='d'*40,reviewed_sha=None,review_verdict=None,rework_report=None)
        self.coordinator._save_track(REPO,42,track)
        self.assertIsNone(self.coordinator._track(REPO,42)['rework_report'])

    def test_upgrade_restores_only_the_failed_prerequisite_run(self):
        recoverable = self.seed_run(1, 'failed', error=PREREQUISITE, attempts=7)
        permanent = self.seed_run(2, 'failed', error='Issue no longer exists', attempts=7)
        app.ensure_schema()
        app.ensure_schema()
        with self.connect() as conn:
            runs = conn.execute('''SELECT id,status,waiting_for_prerequisites,dispatch_attempts
                FROM factory_registry.issue_runs ORDER BY issue_number''').fetchall()
        self.assertEqual(runs, [(recoverable, 'claimed', True, 0), (permanent, 'failed', False, 7)])


if __name__ == '__main__':
    unittest.main()
