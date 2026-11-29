#!/bin/sh
set -eu
case "$1" in amd64) arch=x86_64 ;; arm64) arch=aarch64 ;; *) exit 2 ;; esac
mkdir -p /tmp/gm-deps
while read -r package_arch digest url; do
    [ "$package_arch" = "$arch" ] || continue
    name=${url##*/}
    wget -q -O "/tmp/gm-deps/$name" "$url"
    printf '%s  %s\n' "$digest" "/tmp/gm-deps/$name" | sha256sum -c -
done < /tmp/graphicsmagick-build.lock
apk add --no-network --no-cache /tmp/gm-deps/*.apk
echo '7efa070dc31116b4315061b39f84bc7181e8b060bf61214ec9af851131af9c81  /tmp/graphicsmagick.tar.xz' | sha256sum -c -
mkdir /src
tar -xJf /tmp/graphicsmagick.tar.xz -C /src --strip-components=1
cd /src
./configure --prefix=/usr --sysconfdir=/etc --mandir=/usr/share/man \
    --infodir=/usr/share/info --localstatedir=/var --disable-openmp \
    --disable-static --enable-shared --with-gs-font-dir=/usr/share/fonts/Type1 \
    --with-modules --with-perl --with-quantum-depth=16 --with-threads --with-ttf --with-webp
make -j2
make DESTDIR=/out install
mkdir -p /out/usr/share/licenses/graphicsmagick
cp Copyright.txt /out/usr/share/licenses/graphicsmagick/LICENSE
# Only this locally compiled package is unsigned; all downloaded dependencies
# above and in the runtime update retain Alpine signature verification.
apk mkpkg --files /out --output /graphicsmagick.apk \
    --info name:graphicsmagick --info version:1.3.49-r0 --info arch:"$arch" \
    --info license:MIT --info origin:graphicsmagick \
    --info 'description:GraphicsMagick 1.3.49, built from checksum-locked upstream source' \
    --info 'url:https://graphicsmagick.org/' \
    --info 'depends:ghostscript-fonts so:libbz2.so.1 so:libfreetype.so.6 so:libheif.so.1 so:libjpeg.so.8 so:libltdl.so.7 so:libpng16.so.16 so:libtiff.so.6 so:libwebp.so.7 so:libwebpmux.so.3 so:libwmflite-0.2.so.7 so:libxml2.so.2 so:libz.so.1 so:libzstd.so.1 so:libstdc++.so.6' \
    --info 'provides:cmd:gm=1.3.49-r0 so:libGraphicsMagick.so.3 so:libGraphicsMagickWand.so.2'
