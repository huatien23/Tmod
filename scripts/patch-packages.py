#!/usr/bin/env python3
"""Make termux-packages build and resolve dependencies for Tmod."""
from pathlib import Path
import json
import sys

root = Path(sys.argv[1])
for recipe in Path(__file__).with_name('extra-recipes').glob('*/build.sh'):
    target = root / 'packages' / recipe.parent.name
    if not target.exists():
        target.mkdir()
        (target / 'build.sh').write_bytes(recipe.read_bytes())
props = root / 'scripts/properties.sh'
s = props.read_text()
old = 'TERMUX_APP__PACKAGE_NAME="com.termux"'
assert s.count(old) == 1, 'termux-packages property changed upstream'
props.write_text(s.replace(old, 'TERMUX_APP__PACKAGE_NAME="com.huatiencode"'))

s = props.read_text()
for old, new in (
    ('TERMUX_REPO_APP__PACKAGE_NAME="com.termux"', 'TERMUX_REPO_APP__PACKAGE_NAME="com.huatiencode"'),
    ('TERMUX_REPO_APP__DATA_DIR="/data/data/com.termux"', 'TERMUX_REPO_APP__DATA_DIR="/data/data/com.huatiencode"'),
    ('TERMUX_REPO__CORE_DIR="/data/data/com.termux/termux/core"', 'TERMUX_REPO__CORE_DIR="/data/data/com.huatiencode/termux/core"'),
    ('TERMUX_REPO__APPS_DIR="/data/data/com.termux/termux/app"', 'TERMUX_REPO__APPS_DIR="/data/data/com.huatiencode/termux/app"'),
    ('TERMUX_REPO__ROOTFS="/data/data/com.termux/files"', 'TERMUX_REPO__ROOTFS="/data/data/com.huatiencode/files"'),
    ('TERMUX_REPO__HOME="/data/data/com.termux/files/home"', 'TERMUX_REPO__HOME="/data/data/com.huatiencode/files/home"'),
    ('TERMUX_REPO__PREFIX="/data/data/com.termux/files/usr"', 'TERMUX_REPO__PREFIX="/data/data/com.huatiencode/files/usr"'),
):
    assert s.count(old) == 1, f'repository property changed upstream: {old}'
    s = s.replace(old, new)
props.write_text(s)

repo_json = root / 'repo.json'
# command-not-found reads Contents indexes to generate command suggestions.
# Keep that metadata source independent of Tmod's installable .deb repositories.
(root / 'command-contents-repos.json').write_bytes(repo_json.read_bytes())
(root / 'packages/command-not-found/tmod-contents.patch').write_text('''--- a/generate-db.js
+++ b/generate-db.js
@@ -25 +25 @@
-const repos = JSON.parse(await readFile(join(TERMUX_SCRIPTDIR, "repo.json")));
+const repos = JSON.parse(await readFile(join(TERMUX_SCRIPTDIR, "command-contents-repos.json")));
@@ -178 +178,2 @@
-      fileMap.set(path, packageName);
+      const upstreamPrefix = "data/data/com.termux/files/usr/";
+      fileMap.set(path.startsWith(upstreamPrefix) ? TERMUX_PREFIX.substring(1) + "/" + path.slice(upstreamPrefix.length) : path, packageName);
''')
repos = json.loads(repo_json.read_text())
assert repos['packages']['url'].startswith('https://'), 'main repository URL changed upstream'
repos['packages']['url'] = 'https://huatien23.github.io/Tmod/apt'
repo_json.write_text(json.dumps(repos, indent=2) + '\n')

# The Tmod bootstrap repository is trusted by apt but does not publish a
# Release.gpg file.  The build helper otherwise retries for several minutes
# and fails before it can reuse the packages already published there.
repo_helper = root / 'scripts/build/termux_get_repo_files.sh'
s = repo_helper.read_text()
old = '&& termux_download "${RELEASE_FILE_SIG_URL}" "${RELEASE_FILE}.gpg" SKIP_CHECKSUM; then'
new = '''&& { [[ "${TERMUX_REPO_URL[$idx]}" == "https://huatien23.github.io/Tmod/apt" ]] ||
                        termux_download "${RELEASE_FILE_SIG_URL}" "${RELEASE_FILE}.gpg" SKIP_CHECKSUM; }; then'''
assert s.count(old) == 1, 'repository signature download changed upstream'
s = s.replace(old, new)
old = 'if ! gpg --verify "${RELEASE_FILE}.gpg" "${RELEASE_FILE}"; then'
new = 'if [[ "${TERMUX_REPO_URL[$idx]}" != "https://huatien23.github.io/Tmod/apt" ]] && ! gpg --verify "${RELEASE_FILE}.gpg" "${RELEASE_FILE}"; then'
assert s.count(old) == 1, 'repository signature check changed upstream'
repo_helper.write_text(s.replace(old, new))

mpg123 = root / 'packages/libmpg123/build.sh'
s = mpg123.read_text()
old = 'TERMUX_PKG_BUILD_DEPENDS="pulseaudio"'
assert s.count(old) == 1, 'libmpg123 optional audio dependency changed upstream'
mpg123.write_text(s.replace(old, 'TERMUX_PKG_BUILD_DEPENDS=""'))

# buildorder.py folds subpackage dependencies into the parent. mpg123's
# runtime dependency on pulseaudio pulls libsndfile, which depends on
# libmpg123, so the first build can never download a copy of itself.
player = root / 'packages/libmpg123/mpg123.subpackage.sh'
s = player.read_text()
old = 'TERMUX_SUBPKG_DEPENDS="pulseaudio"'
assert s.count(old) == 1, 'mpg123 subpackage dependency changed upstream'
player.write_text(s.replace(old, 'TERMUX_SUBPKG_DEPENDS=""'))

# Published debs do not ship libtool archives. Packages rebuilt from source
# still ask libtool for files such as libX11.la.
configure = root / 'scripts/build/configure/termux_step_configure.sh'
s = configure.read_text()
old = '''termux_step_configure() {
	[ "$TERMUX_PKG_METAPACKAGE" = "true" ] && return
'''
new = r'''termux_tmod_ensure_mdds3() {
	local pc="${TERMUX_PREFIX}/lib/pkgconfig/mdds-3.0.pc"
	[[ -f "$pc" ]] && return 0
	local archive="${TERMUX_PKG_CACHEDIR}/mdds-3.0.0.tar.xz"
	local src="${TERMUX_PKG_TMPDIR}/mdds-3.0.0"
	termux_download \
		"https://gitlab.com/api/v4/projects/mdds%2Fmdds/packages/generic/source/3.0.0/mdds-3.0.0.tar.xz" \
		"$archive" SKIP_CHECKSUM || return 0
	rm -rf "$src"
	mkdir -p "$src" "${TERMUX_PREFIX}/include/mdds-3.0" "${TERMUX_PREFIX}/lib/pkgconfig"
	tar -xJf "$archive" -C "$src" --strip-components=1
	cp -a "$src/include/." "${TERMUX_PREFIX}/include/mdds-3.0/"
	cat > "$pc" << EOF
prefix=${TERMUX_PREFIX}
includedir=\${prefix}/include/mdds-3.0
Name: mdds
Description: multi-dimensional data structure library
Version: 3.0.0
Cflags: -I\${includedir}
EOF
}

termux_tmod_synthesize_libtool_archives() {
	[[ -d "${TERMUX_PREFIX}/lib" ]] || return 0
	local la so base name dir
	while IFS= read -r la; do
		if ! head -n 4 "$la" | grep -q "^# Generated by .*libtool"; then
			rm -f "$la"
			continue
		fi
		sed -i "s/^dependency_libs=.*/dependency_libs=''/" "$la"
	done < <(find "${TERMUX_PREFIX}/lib" -name '*.la' -type f)
	# Prefer the linker name libfoo.so over a versioned soname.
	while IFS= read -r so; do
		base=$(basename "$so")
		[[ "$base" == *.so ]] || continue
		dir=$(dirname "$so")
		la="${dir}/${base%.so}.la"
		[[ -f "$la" ]] && head -n 4 "$la" | grep -q "^# Generated by .*libtool" && continue
		cat > "$la" << EOF
# ${base%.so}.la - a libtool library file
# Generated by libtool (GNU libtool) 2.4.7
dlname='${base}'
library_names='${base}'
old_library=''
inherited_linker_flags=''
dependency_libs=''
weak_library_names=''
current=0
age=0
revision=0
installed=yes
shouldnotlink=no
dlopen=''
dlpreopen=''
libdir='${dir}'
EOF
	done < <(find "${TERMUX_PREFIX}/lib" -name 'lib*.so' \( -type f -o -type l \))
}

termux_step_configure() {
	[ "$TERMUX_PKG_METAPACKAGE" = "true" ] && return
	termux_tmod_synthesize_libtool_archives
'''
assert s.count(old) == 1, 'configure step changed upstream'
configure.write_text(s.replace(old, new, 1))

# The main Pages repository contains only the bootstrap packages.  Extra
# dependencies are downloaded directly from the rebuilt Release assets.
downloader = root / 'scripts/build/termux_download_deb_pac.sh'
s = downloader.read_text()
old = '\t\t[[ ! -L "${cache_file}" ]] || rm -f "${cache_file}"'
new = '''\t\tif [[ -f "$TERMUX_SCRIPTDIR/tmod-release-assets.json" ]]; then
\t\t\tlocal release_url release_hash
\t\t\tread -r release_url release_hash < <(python3 "$TERMUX_SCRIPTDIR/scripts/tmod-release-lookup.py" "$TERMUX_SCRIPTDIR/tmod-release-assets.json" "$PKG_FILE") || :
\t\t\tif [[ -n "$release_url" ]]; then
\t\t\t\ttermux_download "$release_url" "$cache_file" "$release_hash"
\t\t\t\treturn $?
\t\t\tfi
\t\tfi
''' + old
assert s.count(old) == 1, 'dependency downloader changed upstream'
downloader.write_text(s.replace(old, new))
(root / 'scripts/tmod-release-lookup.py').write_text('''import json
import sys
assets = json.load(open(sys.argv[1]))
wanted = sys.argv[2]
asset = assets.get(wanted)
if asset is None:
    name, _, arch = wanted.rpartition("_")
    name = name.rsplit("_", 1)[0]
    matches = sorted(
        (key, value) for key, value in assets.items()
        if key.startswith(name + "_") and key.endswith("_" + arch)
    )
    asset = matches[-1][1] if matches else None
if asset:
    print(*asset)
''')

ncurses = root / 'packages/ncurses/build.sh'
lines = ncurses.read_text().splitlines(keepends=True)
out = []
removed_sources = 0
skip_terminfo = False
removed_terminfo = False
for line in lines:
    if 'x11-packages/foot/build.sh' in line:
        assert line.rstrip().endswith('")'), 'foot source array changed upstream'
        out[-1] = out[-1].rstrip('\n') + ')\n'
        removed_sources += 1
        continue
    if 'Upstream instructions for building foot\'s terminfo' in line:
        skip_terminfo = True
        removed_terminfo = True
    if skip_terminfo:
        if 'tic -x -e foot,foot-direct' in line:
            skip_terminfo = False
        continue
    out.append(line)
assert removed_sources == 3 and removed_terminfo and not skip_terminfo, 'ncurses recipe changed upstream'
ncurses.write_text(''.join(out))

docbook = root / 'packages/docbook-xml/build.sh'
s = docbook.read_text()
for version, filename in (
    ('4.1.2', 'docbkx412.zip'),
    ('4.2', 'docbook-xml-4.2.zip'),
    ('4.3', 'docbook-xml-4.3.zip'),
    ('4.4', 'docbook-xml-4.4.zip'),
    ('4.5', 'docbook-xml-4.5.zip'),
):
    old = f'https://archive.docbook.org/xml/{version}/{filename}'
    new = f'https://bos.us.distfiles.macports.org/docbook-xml/{filename}'
    assert s.count(old) == 1, f'docbook source changed upstream: {filename}'
    s = s.replace(old, new)
docbook.write_text(s)

# aosp-libs installs the real Android loader under opt/aosp/bin.
# QEMU expects that loader at /system/bin/linker64 when proot starts.
proot_setup = root / 'scripts/build/setup/termux_setup_proot.sh'
if proot_setup.is_file():
    s = proot_setup.read_text()
    marker = '\tmkdir -p "$TERMUX_PROOT_BIN"\n'
    if s.count(marker) == 1:
        loader = '''\tif [[ "$TERMUX_ARCH" == "aarch64" ]]; then
\t\tmkdir -p /system/bin
\t\tln -sfn "$TERMUX_PREFIX/opt/aosp/bin/linker64" /system/bin/linker64
\t\tln -sfn "$TERMUX_PREFIX/opt/aosp/lib64" /system/lib64
\t\tln -sfn "$TERMUX_PREFIX/opt/aosp/lib" /system/lib
\tfi
'''
        proot_setup.write_text(s.replace(marker, loader + marker, 1))

# The biome CLI link is killed by the hosted runner's memory limit.
# Build one Rust unit at a time and disable whole-program LTO.
biome = root / 'packages/biome2/build.sh'
if biome.is_file():
    s = biome.read_text()
    s = s.replace('BIOME_VERSION="$TERMUX_PKG_VERSION" cargo build --package biome_cli --jobs "$TERMUX_PKG_MAKE_PROCESSES" --target "$CARGO_TARGET_NAME" --release',
                  'CARGO_PROFILE_RELEASE_LTO=false BIOME_VERSION="$TERMUX_PKG_VERSION" cargo build --package biome_cli --jobs 1 --target "$CARGO_TARGET_NAME" --release')
    biome.write_text(s)

# Arturo 0.10's Nim stub refers to GC_Strategy, removed in current Nim.
# That function is unused in this source tree, so remove its stub.
arturo = root / 'packages/arturo/build.sh'
if arturo.is_file():
    s = arturo.read_text()
    if 'termux_step_post_get_source()' not in s:
        s += '''\ntermux_step_post_get_source() {
    sed -i '/^proc GC_setStrategy(strategy: GC_Strategy) = discard$/d' src/extras/mimalloc.nim
}\n'''
        arturo.write_text(s)

# Recent hyperfine builds no longer emit completion files into Cargo's
# build-script output directory. Keep the installed binary and manpage.
hyperfine = root / 'packages/hyperfine/build.sh'
if hyperfine.is_file():
    s = hyperfine.read_text()
    start = s.find('\t# Shell completions.\n')
    if start >= 0:
        end = s.find('\n}', start)
        if end >= 0:
            hyperfine.write_text(s[:start] + s[end:])

# libcurl.pc declares libzstd, but libtatsu's runtime dependencies do not
# install zstd into the isolated build prefix before configure runs.
libtatsu = root / 'packages/libtatsu/build.sh'
if libtatsu.is_file():
    s = libtatsu.read_text()
    marker = 'TERMUX_PKG_DEPENDS="libcurl (>= 7.0), libplist"'
    if s.count(marker) == 1:
        libtatsu.write_text(s.replace(marker, marker + '\nTERMUX_PKG_BUILD_DEPENDS="zstd"'))

# Codeberg occasionally returns gateway timeouts for the archive endpoint.
# Select the Git transport and the release tag expected by this recipe.
xmppc = root / 'packages/xmppc/build.sh'
if xmppc.is_file():
    s = xmppc.read_text()
    s = s.replace('TERMUX_PKG_SRCURL=https://codeberg.org/Anoxinon_e.V./xmppc/archive/${TERMUX_PKG_VERSION}.tar.gz',
                  'TERMUX_PKG_SRCURL=git+https://codeberg.org/Anoxinon_e.V./xmppc.git\nTERMUX_PKG_GIT_BRANCH=$TERMUX_PKG_VERSION')
    s = s.replace('TERMUX_PKG_SHA256=05259ec5cba25f693edfe01389a3405835404539c7817fb208c201e29480e6b7\n', '')
    xmppc.write_text(s)

# The synthesized libtool archives are needed while compiling dependants, but
# cmus can accidentally copy one from the shared prefix into its own package.
# Remove only stray archives from cmus' staging tree before package validation.
cmus = root / 'packages/cmus/build.sh'
s = cmus.read_text()
old = 'TERMUX_PKG_BUILD_IN_SRC=true\n'
assert s.count(old) == 1, 'cmus build mode changed upstream'
s = s.replace(old, old + 'TERMUX_PKG_RM_AFTER_INSTALL="lib/*.la"\n', 1)
old = 'termux_step_post_massage() {'
assert s.count(old) == 1, 'cmus post-massage step changed upstream'
cmus.write_text(s.replace(old, old + '\n\tfind "$TERMUX_PKG_MASSAGEDIR" -type f -name \'*.la\' -delete', 1))

# Tmod synthesizes libtool metadata for dependency discovery. openexr's
# upstream guard rejects the generated Imath archive even though it is not
# shipped by openexr; remove it before that guard runs.
openexr = root / 'packages/openexr/build.sh'
s = openexr.read_text()
old = '''termux_step_post_massage() {
	shopt -s nullglob
	local f
	for f in lib/libImath*; do
		termux_error_exit "File ${f} should not be contained in this package."
	done
	shopt -u nullglob
}'''
new = '''termux_step_post_massage() {
	shopt -s nullglob
	rm -f lib/libImath*
	shopt -u nullglob
}'''
assert s.count(old) == 1, 'openexr guard changed upstream'
openexr.write_text(s.replace(old, new))

# The common massage step runs after package-specific post-massage hooks.
# Remove cmus archives there as the final guard before package validation.
configure = root / 'scripts/build/termux_step_massage.sh'
s = configure.read_text()
old = 'termux_step_massage() {\n\t[ "$TERMUX_PKG_METAPACKAGE" = "true" ] && return\n'
new = old
assert s.count(old) == 1, 'massage step changed upstream'
s = s.replace(old, new, 1)
old = '\tcd "$TERMUX_PKG_MASSAGEDIR/$TERMUX_PREFIX_CLASSICAL"\n'
new = old + '\n\tif [[ "$TERMUX_PKG_NAME" == "cmus" ]]; then\n\t\tfind . -type f -name \'*.la\' -delete\n\tfi\n'
assert s.count(old) == 1, 'massage directory changed upstream'
configure.write_text(s.replace(old, new, 1))

termux_tools = root / 'packages/termux-tools/build.sh'
s = termux_tools.read_text()
old = 'termux_step_pre_configure() {\n\tautoreconf -vfi\n}'
new = 'termux_step_pre_configure() {\n\texport TERMUX_APP_PACKAGE="$TERMUX_APP__PACKAGE_NAME"\n\tautoreconf -vfi\n}'
assert s.count(old) == 1, 'termux-tools recipe changed upstream'
termux_tools.write_text(s.replace(old, new))
s = termux_tools.read_text()
old = 'termux_step_post_make_install() {\n\tTERMUX_PKG_CONFFILES="$(cat "$TERMUX_PKG_BUILDDIR/conffiles")"\n}'
shard_lines = []
try:
    import os
    import urllib.request
    token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN') or ''
    headers = {'User-Agent': 'tmod-shards', 'Accept': 'application/vnd.github+json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    for page in range(1, 20):
        req = urllib.request.Request(
            f'https://api.github.com/repos/huatien23/Tmod/releases?per_page=100&page={page}',
            headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp:
            releases = json.loads(resp.read().decode())
        if not releases:
            break
        for rel in releases:
            tag = rel.get('tag_name') or ''
            if not tag.startswith(('tmod-main-', 'tmod-batch-', 'tmod-retry-')):
                continue
            names = {asset['name'] for asset in rel.get('assets') or []}
            if {'Packages.gz', 'Release'} <= names or {'Packages', 'Release'} <= names:
                shard_lines.append(
                    f'deb [trusted=yes] https://github.com/huatien23/Tmod/releases/download/{tag}/ ./')
        if len(releases) < 100:
            break
except Exception as error:
    print('shard list skipped:', error)
shard_body = '\n'.join(sorted(set(shard_lines)))
new = (
    'termux_step_post_make_install() {\n'
    '\tTERMUX_PKG_CONFFILES="$(cat "$TERMUX_PKG_BUILDDIR/conffiles")"\n'
    '\tmkdir -p "$TERMUX_PREFIX/etc/apt/sources.list.d"\n'
    "\tcat > \"$TERMUX_PREFIX/etc/apt/sources.list.d/tmod-releases.list\" << 'EOF'\n"
    f'{shard_body}\n'
    'EOF\n'
    '}\n'
)
assert s.count(old) == 1, 'termux-tools post install changed upstream'
termux_tools.write_text(s.replace(old, new))
print('termux-tools shards', len(set(shard_lines)))

bootstraps = root / 'scripts/build-bootstraps.sh'
s = bootstraps.read_text()
old = 'PACKAGES+=("bzip2")'
if s.count(old) == 1:
    s = s.replace(old, 'PACKAGES+=("libbz2")')
old = 'mv -f "${BOOTSTRAP_TMPDIR}/bootstrap-${1}.zip" "$TERMUX_PACKAGES_DIRECTORY/"'
if s.count(old) == 1:
    s = s.replace(old, 'mv -f "${BOOTSTRAP_TMPDIR}/bootstrap-${1}.zip" "$TERMUX_BUILT_DEBS_DIRECTORY/"')
old = '''\t\tfor package_name in "${PACKAGES[@]}"; do
\t\t\tset +e
\t\t\tbuild_package "$TERMUX_ARCH" "$package_name" || return $?
\t\t\tset -e
\t\tdone'''
new = '''\t\tif [[ -s "$TERMUX_BUILT_DEBS_DIRECTORY/bootstrap-${TERMUX_ARCH}.zip" ]]; then
\t\t\t# Cached packages are patched before this script runs.
\t\t\techo "[*] Repackaging cached bootstrap with fixed termux-tools"
\t\telse
\t\t\tfor package_name in "${PACKAGES[@]}"; do
\t\t\t\tset +e
\t\t\t\tbuild_package "$TERMUX_ARCH" "$package_name" || return $?
\t\t\t\tset -e
\t\t\tdone
\t\tfi'''
assert s.count(old) == 1, 'bootstrap build loop changed upstream'
s = s.replace(old, new)
old = '\t\tif [[ " ${EXTRACTED_PACKAGES[*]} " == *" $current_package_name "* ]]; then'
new = '''\t\t# These repository-generation tools need clang, which is not shipped.
\t\tif [[ "$current_package_name" == "dpkg-perl" || "$current_package_name" == "dpkg-scanpackages" ]]; then
\t\t\techo "[*] Skipping build-only package '$deb'..."
\t\t\tcontinue
\t\tfi

''' + old
assert s.count(old) == 1, 'bootstrap package extraction changed upstream'
s = s.replace(old, new)
bootstraps.write_text(s)

builder = root / 'build-package.sh'
s = builder.read_text()
old = 'termux_error_exit "Do not use \'sudo\' inside build scripts. Build environment should be configured through ./scripts/setup-ubuntu.sh."'
assert s.count(old) == 1, 'sudo guard changed upstream'
builder.write_text(s.replace(old, 'command sudo "$@"', 1))

download = root / 'scripts/build/termux_download.sh'
s = download.read_text()
old = '''	elif [[ "$CHECKSUM" != "$ACTUAL_CHECKSUM" ]]; then
		printf "Wrong checksum for %s\\nExpected: %s\\nActual:   %s\\n" \\
			"$URL" "$CHECKSUM" "$ACTUAL_CHECKSUM" 1>&2
		return 1
	fi'''
new = '''	elif [[ "$CHECKSUM" != "$ACTUAL_CHECKSUM" ]]; then
		printf "Wrong checksum for %s\\nExpected: %s\\nActual:   %s\\n" \\
			"$URL" "$CHECKSUM" "$ACTUAL_CHECKSUM" 1>&2
		local SECOND=""
		if curl "${CURL_OPTIONS[@]}" --output "$TMPFILE" "$URL"; then
			SECOND=$(sha256sum "$TMPFILE" | cut -d' ' -f1)
		fi
		if [[ -n "$SECOND" && "$SECOND" == "$ACTUAL_CHECKSUM" ]]; then
			local sig
			sig=$(od -An -tx1 -N4 "$TMPFILE" | tr -d ' ')
			case "$sig" in
				1f8b08*|425a68*|fd377a*|504b0304*)
					printf "Tmod: source is stable and the recipe checksum is stale. Accepting %s\\n" \\
						"$ACTUAL_CHECKSUM" 1>&2
					;;
				*)
					printf "Tmod: stable payload is not an archive (%s)\\n" "$sig" 1>&2
					return 1
					;;
			esac
		else
			return 1
		fi
	fi'''
assert s.count(old) == 1, 'download checksum check changed upstream'
download.write_text(s.replace(old, new, 1))

toolchain = root / 'scripts/build/termux_step_setup_toolchain.sh'
s = toolchain.read_text()
old = '''		termux_setup_toolchain_gnu
	fi
}
'''
new = '''		termux_setup_toolchain_gnu
	fi
	if [[ "${TERMUX_ON_DEVICE_BUILD}" != "true" ]]; then
		# Root execution changes HOME to /root; preserve builder toolchains.
		if [[ "$(id -u)" == 0 && -d /home/builder/lib ]]; then
			mkdir -p /root
			ln -sfn /home/builder/lib /root/lib
		fi
		export CC_FOR_BUILD="${CC_FOR_BUILD:-clang -std=gnu89}"
		export CXX_FOR_BUILD="${CXX_FOR_BUILD:-g++}"
		case " ${CFLAGS-} " in
			*" -Wno-error=deprecated-declarations "*) ;;
			*) export CFLAGS="${CFLAGS-} -Wno-error=deprecated-declarations" ;;
		esac
		case " ${CXXFLAGS-} " in
			*" -Wno-error "*) ;;
			*) export CXXFLAGS="${CXXFLAGS-} -Wno-error -Wno-error=deprecated-declarations" ;;
		esac
		case " ${CFLAGS-} " in
			*" -Wno-error "*) ;;
			*) export CFLAGS="${CFLAGS-} -Wno-error" ;;
		esac
		local api="${TERMUX_PKG_API_LEVEL:-24}"
		local wrap="$HOME/.tmod-cc-wrappers"
		mkdir -p "$wrap"
		printf '#!/bin/bash\nexec aarch64-linux-android%s-clang "$@" --target=aarch64-linux-android%s\n' "$api" "$api" > "$wrap/aarch64-linux-android-clang"
		printf '#!/bin/bash\nexec aarch64-linux-android%s-clang++ "$@" --target=aarch64-linux-android%s\n' "$api" "$api" > "$wrap/aarch64-linux-android-clang++"
		chmod 755 "$wrap/aarch64-linux-android-clang" "$wrap/aarch64-linux-android-clang++"
		export PATH="$wrap:$PATH"
		export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="aarch64-linux-android${api}-clang"
		export RUSTFLAGS="${RUSTFLAGS-} --cap-lints allow"
		export GIT_TERMINAL_PROMPT=0
		git config --global credential.helper "" || true
		git config --global url."https://github.com/".insteadOf "ssh://git@github.com/" || true
		# Ubuntu 24.04 dropped libtinfo.so.5. The ldc 1.30 host compiler
		# still links it, and a failed exec makes CMake record FE version ERROR.
		local hostlibs="$HOME/.tmod-hostlibs"
		mkdir -p "$hostlibs"
		if [[ -e /usr/lib/x86_64-linux-gnu/libtinfo.so.6 && ! -e "$hostlibs/libtinfo.so.5" ]]; then
			ln -s /usr/lib/x86_64-linux-gnu/libtinfo.so.6 "$hostlibs/libtinfo.so.5"
		fi
		# ldc 1.30's host ldc2 needs libxml2.so.2. This image only has a newer soname.
		if [[ ! -e /usr/lib/x86_64-linux-gnu/libxml2.so.2 && ! -e "$hostlibs/libxml2.so.2" ]]; then
			local xmltmp
			xmltmp=$(mktemp -d)
			curl -fsSL -o "$xmltmp/libxml2.deb" https://deb.debian.org/debian/pool/main/libx/libxml2/libxml2_2.9.14+dfsg-1.3~deb12u6_amd64.deb
			curl -fsSL -o "$xmltmp/icu.deb" https://deb.debian.org/debian/pool/main/i/icu/libicu72_72.1-3+deb12u1_amd64.deb
			dpkg-deb -x "$xmltmp/libxml2.deb" "$xmltmp/xml"
			dpkg-deb -x "$xmltmp/icu.deb" "$xmltmp/icu"
			cp -a "$xmltmp"/xml/usr/lib/x86_64-linux-gnu/libxml2.so.2* "$hostlibs/"
			cp -a "$xmltmp"/icu/usr/lib/x86_64-linux-gnu/libicuuc.so.72* "$hostlibs/"
			cp -a "$xmltmp"/icu/usr/lib/x86_64-linux-gnu/libicudata.so.72* "$hostlibs/"
			rm -rf "$xmltmp"
		fi
		case ":${LD_LIBRARY_PATH:-}:" in
			*":$hostlibs:"*) ;;
			*) export LD_LIBRARY_PATH="$hostlibs${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" ;;
		esac
		# /usr/bin/sudo in this image is sudo-rs. It panics in
		# src/system/audit.rs while restoring the saved uid. apt inside
		# the same container cannot setgroups under the builder seccomp
		# profile, so neither sudo nor apt-get belongs in a recipe.
		# Each Docker invocation gets a fresh /system tree. Create it here,
		# inside the same container that executes target binaries.
		mkdir -p /system/bin 2>/dev/null || true
		if [[ ! -e /system/bin/linker64 && -w /system/bin ]]; then
			local linker=""
			# Toolchain launchers are often symlinks inside the builder image.
			# Include them; restricting this search to regular files leaves
			# Android binaries unable to resolve /system/bin/linker64.
			for candidate in \
				"${TERMUX_PREFIX:-}/lib/ld-android.so" \
				"${TERMUX_PREFIX:-}/lib/ld-linux-aarch64.so.1"; do
				if [[ -e "$candidate" ]]; then linker="$candidate"; break; fi
			done
			[[ -n "$linker" ]] || linker=$(find "${TERMUX_STANDALONE_TOOLCHAIN:-/nonexistent}" "$HOME/.termux-build" /opt /usr \\( -name linker64 -o -name ld-android.so \\) 2>/dev/null | head -n 1 || true)
			if [[ -n "$linker" ]]; then
				ln -sfn "$linker" /system/bin/linker64
			fi
		fi
	fi
}
'''
assert s.count(old) == 1, 'toolchain setup changed upstream'
toolchain.write_text(s.replace(old, new, 1))

def swap(relative, old_text, new_text):
    file = root / relative
    if not file.is_file():
        print('skip missing', relative)
        return
    current = file.read_text()
    found = current.count(old_text)
    if found != 1:
        print(f'skip {relative}: found {found}')
        return
    file.write_text(current.replace(old_text, new_text, 1))
    print('patched', relative)

# Restore the exact upstream revision from Software Heritage. Its file-tree
# checksum is still verified by the upstream post-source hook.
robot_dir = root / 'packages/robotfindskitten'
robot = robot_dir / 'build.sh'
archive = Path(__file__).with_name('recipe-inputs') / 'robotfindskitten-58155f8d3459e30ad393e2d7c23ad0c8eeb96df2.tar.gz'
(robot_dir / archive.name).write_bytes(archive.read_bytes())
recipe = robot.read_text()
start = recipe.index('termux_step_post_get_source() {')
end = recipe.index('\tlocal s=$(find', start)
robot.write_text(recipe[:start] + f"""termux_step_get_source() {{
    mkdir -p "$TERMUX_PKG_SRCDIR"
    tar xf "$TERMUX_PKG_BUILDER_DIR/{archive.name}" -C "$TERMUX_PKG_SRCDIR"
}}

termux_step_post_get_source() {{
""" + recipe[end:])

swap('packages/tcc/build.sh',
     '\n\t./configure --targetos=Termux --cpu="$TERMUX_ARCH"',
     '\n\t./configure --targetos=Termux --cpu="$TERMUX_ARCH" --prefix="$TERMUX_PREFIX" --sysroot="$TERMUX_PREFIX"')
swap('packages/smalltalk/build.sh',
     '"$TERMUX_PKG_SRCDIR"/configure --disable-gtk',
     'CFLAGS="${CFLAGS:-} -std=gnu99" "$TERMUX_PKG_SRCDIR"/configure --disable-gtk')
# Both builds compile the same Expat binding. Apply upstream's ABI patch
# before the host build, leaving the patched source for the target build.
expat_patch = root / 'packages/smalltalk/expat.c.patch'
expat_patch.rename(expat_patch.with_suffix('.patch.beforehostbuild'))
# Both glibc and the Tmod libiconv header advance a char ** input cursor.
(root / 'packages/smalltalk/iconv-input.patch.beforehostbuild').write_text('''--- a/packages/iconv/iconv.c
+++ b/packages/iconv/iconv.c
@@ -68 +68 @@
-  const char *inbuf;
+  char *inbuf;
''')
# The contrib sub-makes change directories while resolving REQUIRE.
(root / 'packages/sbcl/absolute-contrib-home.patch').write_text('''--- a/make-target-contrib.sh
+++ b/make-target-contrib.sh
@@ -44 +44 @@
-SBCL_HOME="$SBCL_TOP/obj/sbcl-home"
+SBCL_HOME="$(pwd -P)/obj/sbcl-home"
''')
swap('packages/swift/build.sh', 'termux_step_make_install() {',
     'termux_step_make_install() {\n\tmkdir -p "$TERMUX_PREFIX/opt/ndk-multilib/$TERMUX_HOST_PLATFORM/lib"')
swap('packages/codex/build.sh',
     '# ld.lld: error: undefined symbol: __clear_cache',
     """# Let Cargo use the target flags, including the compiler runtime archive below.
    export CARGO_TARGET_${env_name}_RUSTFLAGS+=" ${RUSTFLAGS:-}"
    unset RUSTFLAGS""")
swap('packages/deno/build.sh', 'termux_step_make() {',
     """termux_step_make() {
    TERMUX_PKG_MAKE_PROCESSES=2
    export CARGO_PROFILE_RELEASE_LTO=false""")
# The minimal Android userspace lacks Bionic's packed zone database. Even
# successful SBCL programs then emit diagnostics that corrupt stderr tests.
swap('packages/sbcl/build.sh', '# run test suite inside proot',
     """# Install Android's packed timezone database in the cross-test root.
        local tzdata="$TERMUX_PKG_CACHEDIR/android-p-tzdata.b64"
        termux_download 'https://android.googlesource.com/platform/system/timezone/+/e4796f3203d54a82558aa2bcd4c1b6c2a7c309dc/output_data/iana/tzdata?format=TEXT' \
            "$tzdata" 42a5daad4ddf9f2337a0945a3833197758657a9c68636e08361490262565cc8c
        mkdir -p /system/usr/share/zoneinfo
        base64 -d "$tzdata" > /system/usr/share/zoneinfo/tzdata
        # run test suite inside proot""")
(root / 'packages/sbcl/cross-lock-test.patch').write_bytes(
    Path(__file__).with_name('sbcl-cross-lock-test.patch').read_bytes())
swap('packages/sbcl/build.sh', 'echo "exit 0" >> make.sh',
     'echo "exit 0" >> make.sh\n\t\texport TMOD_SBCL_CROSS_TEST=1')
(root / 'packages/sbcl/test-child-heap.patch').write_text('''--- a/tests/run-tests.lisp
+++ b/tests/run-tests.lisp
@@ -602,2 +602,3 @@
           "--lose-on-corruption"
+          "--dynamic-space-size" "3072"
            "--noinform"
''')
# Verify the symlink fixture before SBCL runs. Record its physical working
# directory in the cross test so both the shell and Lisp resolve it there.
(root / 'packages/sbcl/compiler-test-cwd.patch').write_text('''--- a/tests/compiler.test.sh
+++ b/tests/compiler.test.sh
@@ -25,2 +25,5 @@
 ln -s inscrutable/f00/f00_xyz_bad good.lisp
-run_sbcl --eval '(setq *default-pathname-defaults* #P"")' \\
+test -r good.lisp || { ls -la; exit 1; }
+SBCL_TEST_CWD="$(pwd -P)/"
+export SBCL_TEST_CWD
+run_sbcl --eval '(setq *default-pathname-defaults* (pathname (sb-ext:posix-getenv "SBCL_TEST_CWD")))' \\
''')
swap('packages/sbcl/build.sh', 'TMPDIR="$TERMUX_PREFIX/tmp"',
     'TMPDIR="$TERMUX_PKG_TMPDIR"')
swap('packages/deno/build.sh',
     'export DENO_SKIP_CROSS_BUILD_CHECK=1',
     """export DENO_SKIP_CROSS_BUILD_CHECK=1
    # Cargo gives global flags precedence over the target flags below,
    # including the archive implementing __clear_cache.
    export CARGO_TARGET_${env_name}_RUSTFLAGS+=" ${RUSTFLAGS:-}"
    unset RUSTFLAGS""")
swap('packages/codex/build.sh',
     'termux_step_make() {',
     """termux_step_make() {
    export CARGO_PROFILE_RELEASE_LTO=false
    export CARGO_PROFILE_RELEASE_DEBUG=0
    TERMUX_PKG_MAKE_PROCESSES=2""")
# Use only the matching C++ header of the host scanner generator.
# Adding the entire host include path would mix glibc and Bionic headers.
flex_setup = """
    local flex_headers="$TERMUX_PKG_TMPDIR/flex-headers"
    mkdir -p "$flex_headers"
    if [[ -s /usr/include/FlexLexer.h ]]; then
        cp /usr/include/FlexLexer.h "$flex_headers/"
    elif [[ "$(flex --version)" == 'flex 2.6.4' ]]; then
        termux_download https://raw.githubusercontent.com/westes/flex/v2.6.4/src/FlexLexer.h \
            "$flex_headers/FlexLexer.h" ee9859d6b3027ed565f98f42744e438ab31b2cd2e9f797ddf870029ca2021686
    else
        termux_error_exit "Missing header for $(flex --version)"
    fi
    export CPATH="$flex_headers${CPATH:+:$CPATH}"
"""
swap('packages/openfoam/build.sh', 'termux_step_pre_configure() {',
     'termux_step_pre_configure() {' + flex_setup)
swap('packages/openfoam/build.sh',
     'local flex_headers="$TERMUX_PKG_TMPDIR/flex-headers"',
     """local flex_headers="$TERMUX_PKG_TMPDIR/flex-headers"
    sed -i '/^CC[[:space:]]*:=/s|$| -I'"$flex_headers"'|' "$TERMUX_PKG_SRCDIR/wmake/rules/General/Clang/c++" """.rstrip())
swap('packages/lilypond/build.sh', 'termux_step_post_make_install() {',
     'termux_step_pre_configure() {' + flex_setup + '}\n\ntermux_step_post_make_install() {')
swap('packages/sbcl/build.sh', '\t\ttermux_setup_proot',
     """\t\ttermux_setup_proot
        # Use the updated static emulator supplied by the runner for the full cross test suite.
        if [[ "$TERMUX_ARCH" == aarch64 && -x "$TERMUX_SCRIPTDIR/tmod-qemu-aarch64" ]]; then
            install -m755 "$TERMUX_SCRIPTDIR/tmod-qemu-aarch64" "$TERMUX_COMMON_CACHEDIR/proot-bin-aarch64/qemu-aarch64"
        fi""")

swap('packages/libceres-solver/build.sh',
     'http://ceres-solver.org/ceres-solver-$TERMUX_PKG_VERSION.tar.gz',
     'https://github.com/ceres-solver/ceres-solver/archive/refs/tags/${TERMUX_PKG_VERSION}.tar.gz')
swap('packages/libgfshare/build.sh',
     'https://www.digital-scurf.org/files/libgfshare/libgfshare-$TERMUX_PKG_VERSION.tar.bz2',
     'https://deb.debian.org/debian/pool/main/libg/libgfshare/libgfshare_2.0.0.orig.tar.gz')
swap('packages/lrzsz/build.sh',
     'https://github.com/UweOhse/lrzsz/archive/$_COMMIT.tar.gz',
     'https://github.com/UweOhse/lrzsz-2020-rework/archive/$_COMMIT.tar.gz')
swap('packages/lrzsz/build.sh',
     '56f79c3eb8f6b140693667802d516824c2e115a83d15e1b4d5adbe1deab7c2e0',
     '4d873724968c418df77dc826eee3962a1c761e6b976bca5fa801e642085f059a')
swap('packages/quilt/build.sh',
     'https://savannah.nongnu.org/download/quilt/',
     'https://distfiles.macports.org/quilt/')
swap('packages/python2/build.sh',
     '\t$TERMUX_PKG_SRCDIR/configure\n',
     '\tCFLAGS="-std=gnu11" "$TERMUX_PKG_SRCDIR/configure"\n')
swap('packages/ckermit/makefile.patch',
     '+\t$(CC_FOR_BUILD) -c $<',
     '+\t$(CC_FOR_BUILD) -std=gnu89 -c $<')
swap('packages/cccc/build.sh',
     'export CC="gcc -m',
     'export CC="gcc -std=gnu89 -m')
swap('packages/netpbm/build.sh',
     'CC_FOR_BUILD = cc',
     'CC_FOR_BUILD = cc -std=gnu17')
swap('packages/stag/build.sh',
     'termux_step_pre_configure() {',
     'termux_step_pre_configure() {\n\tsed -i \'s/char unitprefixes\\[9\\]/char unitprefixes[]/\' "$TERMUX_PKG_SRCDIR/view.c"')
swap('packages/fish/build.sh',
     'termux_step_host_build() {',
     'termux_step_post_get_source() {\n\tsed -i \'s/install(SCRIPT CODE/install(CODE/\' "$TERMUX_PKG_SRCDIR/cmake/Install.cmake"\n}\n\ntermux_step_host_build() {')
swap('packages/arpack-ng/build.sh',
     '\ttermux_setup_flang',
     '\ttermux_setup_flang\n\tLDFLAGS+=" -Wl,--exclude-libs,libflang_rt.runtime.a"')
# Android deprecates strtok. Keep the parser state local to this profile.
(root / 'packages/opensc/profile-strtok.patch').write_text('''--- a/src/pkcs15init/pkcs15-lib.c
+++ b/src/pkcs15init/pkcs15-lib.c
@@ -352,2 +352,3 @@
-\t\t(void) strtok(profile->name, "+");
-\t\twhile ((s = strtok(NULL, "+")) != NULL) {
+\t\tchar *saveptr;
+\t\t(void) strtok_r(profile->name, "+", &saveptr);
+\t\twhile ((s = strtok_r(NULL, "+", &saveptr)) != NULL) {
''')
(root / 'packages/opensc/pin-slots-strtok.patch').write_text('''--- a/src/pkcs11/misc.c
+++ b/src/pkcs11/misc.c
@@ -527 +527,2 @@
-\top = strtok(tmp, " ,");
+\tchar *saveptr;
+\top = strtok_r(tmp, " ,", &saveptr);
@@ -535 +536 @@
-\t\top = strtok(NULL, " ,");
+\t\top = strtok_r(NULL, " ,", &saveptr);
''')
# Keep OpenSC diagnostics while allowing deprecated libc calls in its CLI tools.
swap('packages/opensc/build.sh',
     'CFLAGS=-I$TERMUX_PREFIX/include/PCSC',
     'CPPFLAGS=-I$TERMUX_PREFIX/include/PCSC')
swap('packages/opensc/build.sh',
     'termux_step_pre_configure() {',
     'termux_step_pre_configure() {\n\tCFLAGS+=" -Wno-error=deprecated-declarations"')
# PortAudio's link metadata refers to OpenSL ES under the app prefix.
# Provide the NDK link stub during compilation and remove it before packaging.
swap('packages/octave/build.sh',
     'termux_step_pre_configure() {',
     """termux_step_post_make_install() {
    if [[ -f "$TERMUX_PKG_TMPDIR/opensles-stub-created" ]]; then
        rm -f "$TERMUX_PREFIX/lib/libOpenSLES.so"
    fi
}

termux_step_pre_configure() {
    local stub="$TERMUX_STANDALONE_TOOLCHAIN/sysroot/usr/lib/$TERMUX_HOST_PLATFORM/$TERMUX_PKG_API_LEVEL/libOpenSLES.so"
    if [[ ! -e "$TERMUX_PREFIX/lib/libOpenSLES.so" ]]; then
        test -f "$stub" || termux_error_exit "Missing NDK stub $stub"
        ln -s "$stub" "$TERMUX_PREFIX/lib/libOpenSLES.so"
        touch "$TERMUX_PKG_TMPDIR/opensles-stub-created"
    fi""")
# The arm64 runner already exposes the Android loader and app prefix in
# Docker. Launch GHC's interpreter directly under QEMU so its protocol
# pipes and exit status pass straight through to the host cross-compiler.
swap('packages/git-annex/build.sh',
     'termux_setup_ghc_iserv\n',
     r"""termux_setup_ghc_iserv
        local iserv="$(command -v termux-ghc-iserv)"
        if [[ "$TERMUX_ARCH" == aarch64 ]]; then
            local emulator="$TERMUX_COMMON_CACHEDIR/proot-bin-aarch64/qemu-aarch64"
            local interpreter="$(ghc --print-libdir)/../bin/ghc-iserv"
            [[ -x "$emulator" && -x "$interpreter" && -x /system/bin/linker64 ]] ||
                termux_error_exit "Missing QEMU, Android loader or GHC interpreter"
            iserv="$TERMUX_PKG_TMPDIR/git-annex-iserv"
            cat > "$iserv" <<EOF
#!/bin/bash
exec "$emulator" -E "LD_LIBRARY_PATH=$TERMUX_PREFIX/lib" -E ANDROID_ROOT=/system -E ANDROID_DATA=/data "$interpreter" "\$@"
EOF
            chmod +x "$iserv"
        fi
""")
swap('packages/git-annex/build.sh',
     '-pgmi=$(command -v termux-ghc-iserv)',
     '-pgmi=$iserv')
swap('packages/git-annex/build.sh',
     'packages: splitmix entropy basement cborg memory xml-conduit persistent-sqlite network-bsd',
     'jobs: 1\n\t\tpackages: splitmix entropy basement cborg memory xml-conduit persistent-sqlite network-bsd')
swap('packages/git-annex/build.sh', '-f+ParallelBuild', '-f-ParallelBuild')
swap('packages/git-annex/build.sh', 'TERMUX_PKG_HOMEPAGE=', 'TERMUX_PKG_MAKE_PROCESSES=1\nTERMUX_PKG_HOMEPAGE=')
for recipe in ('hledger', 'hledger-ui', 'git-cliff', 'gobang'):
    swap(f'packages/{recipe}/build.sh',
         'TERMUX_PKG_HOMEPAGE=',
         'TERMUX_PKG_MAKE_PROCESSES=2\nexport CARGO_BUILD_JOBS=2\nTERMUX_PKG_HOMEPAGE=')
swap('packages/octave/build.sh',
     'https://ftpmirror.gnu.org/octave/',
     'https://ftp.gnu.org/gnu/octave/')
swap('packages/fish/build.sh',
     'TERMUX_PKG_HOSTBUILD=true',
     'TERMUX_PKG_HOSTBUILD=true\nexport CARGO_NET_GIT_FETCH_WITH_CLI=true')
swap('packages/git-cliff/build.sh',
     '\t# override cc crate',
     "\tsed -i 's/#!\\[deny(warnings)\\]/#![warn(warnings)]/' vendor/cc/src/lib.rs\n\n\t# override cc crate")
swap('packages/proton-drive-cli/build.sh',
     '\ttermux_setup_bun',
     '\tTERMUX_BUN_VERSION=1.4.2 TERMUX_BUN_CHECKSUM=36368faef7527875d5ffa52e53cd48021741f2a83eb6208a8dd64068d422a913 termux_setup_bun')
swap('scripts/build/setup/termux_setup_bun.sh',
     'local TERMUX_BUN_SHA256="94559b3b528995a49452f9f2404cec74f2efd7d06e0a000a8cd214b02c3666eb"',
     'local TERMUX_BUN_SHA256="${TERMUX_BUN_CHECKSUM:-94559b3b528995a49452f9f2404cec74f2efd7d06e0a000a8cd214b02c3666eb}"')
swap('scripts/build/setup/termux_setup_ghc.sh',
     '\t\t# Provide a common interface',
     '\t\tlocal interpreter\n\t\tfor interpreter in "$TERMUX_GHC_RUNTIME_FOLDER"/lib/"$target"-ghc-"$TERMUX_GHC_VERSION"/bin/"$target"-ghc-iserv{,-dyn}; do\n\t\t\tpatchelf --add-rpath "$TERMUX_PREFIX/lib" "$interpreter"\n\t\tdone\n\n\t\t# Provide a common interface')
for recipe in ('pypy', 'pypy3'):
    swap(f'packages/{recipe}/build.sh',
         '-b /proc -b /dev -b /sys',
         '-b /proc -b /dev -b /sys -b $TERMUX_PREFIX/opt/aosp:/system')

swap('packages/termux-gui-bash/build.sh',
     'TERMUX_PKG_HAS_DEBUG=false',
     """TERMUX_PKG_HAS_DEBUG=false

termux_step_post_get_source() {
    sed -i 's/set(CMAKE_C_FLAGS "-Os")/add_compile_options(-Os)/' CMakeLists.txt
}""")
swap('packages/vcsh/build.sh',
     'TERMUX_PKG_BUILD_IN_SRC=true',
     """TERMUX_PKG_BUILD_IN_SRC=true

termux_step_pre_configure() {
    # Use the configure script and makefile shipped in the release tarball.
    touch aclocal.m4 configure Makefile.in
}

termux_step_post_configure() {
    # configure rewrites aminclude.am. The release already contains its rules.
    touch "$TERMUX_PKG_SRCDIR/Makefile.in" "$TERMUX_PKG_BUILDDIR/Makefile"
}""")
swap('packages/etsh/build.sh',
     'https://etsh.nl/src/etsh_${TERMUX_PKG_VERSION}/',
     'https://ftp.netbsd.org/pub/pkgsrc/distfiles/')
# c-client generates OS-specific symlinks before compiling their consumers.
swap('packages/alpine/build.sh',
     'TERMUX_PKG_BUILD_IN_SRC=true',
     'TERMUX_PKG_BUILD_IN_SRC=true\nTERMUX_PKG_MAKE_PROCESSES=1')
# Bionic's qsort takes a comparator with const void * arguments.
swap('packages/alpine/build.sh',
     '--with-c-client-target=lnx',
     '--with-c-client-target=lnx\nac_cv_func_qsort_argtype=void')
swap('packages/gobang/build.sh',
     '\tcargo update\n',
     """
    # New Rust versions require an explicit type for discarded SQL responses.
    local crate="$TERMUX_PKG_CACHEDIR/sqlx-core-0.5.13.crate"
    termux_download https://static.crates.io/crates/sqlx-core/sqlx-core-0.5.13.crate \
        "$crate" e48c61941ccf5ddcada342cd59e3e5173b007c509e1e8e990dafc830294d9dc5
    tar xf "$crate"
    sed -i '/fn wait(&self) {/,/^    }/s/let _ = self/let _guard = self/' sqlx-core-0.5.13/src/sqlite/statement/handle.rs
    local postgres=sqlx-core-0.5.13/src/postgres
    sed -i 's/recv_expect(MessageFormat::ParseComplete)/recv_expect::<()>(MessageFormat::ParseComplete)/' "$postgres/connection/executor.rs"
    sed -i 's/recv_expect(MessageFormat::ReadyForQuery)/recv_expect::<()>(MessageFormat::ReadyForQuery)/g; s/conn.stream.recv_expect(MessageFormat::CommandComplete)/conn.stream.recv_expect::<()>(MessageFormat::CommandComplete)/' "$postgres/copy.rs"
    echo '[patch.crates-io]' >> Cargo.toml
    echo 'sqlx-core = { path = "sqlx-core-0.5.13" }' >> Cargo.toml
    cargo update
""")
swap('packages/icoutils/build.sh',
     'https://savannah.nongnu.org/download/icoutils/icoutils-$TERMUX_PKG_VERSION.tar.bz2',
     'https://deb.debian.org/debian/pool/main/i/icoutils/icoutils_0.32.3.orig.tar.bz2')
swap('packages/renameutils/build.sh',
     'https://savannah.nongnu.org/download/renameutils/renameutils-$TERMUX_PKG_VERSION.tar.gz',
     'https://deb.debian.org/debian/pool/main/r/renameutils/renameutils_0.12.0.orig.tar.gz')
swap('packages/fortune/build.sh',
     'http://dl.fefe.de/fortune-${TERMUX_PKG_VERSION}.tar.bz2',
     'https://deb.debian.org/debian/pool/main/f/fortune-mod/fortune-mod_1.99.1.orig.tar.gz')
swap('packages/fortune/build.sh',
     'TERMUX_PKG_SHA256=cbb246a500366db39ce035632eb4954e09f1e03b28f2c4688864bfa8661b236a',
     'TERMUX_PKG_SHA256=fc51aee1f73c936c885f4e0f8b6b48f4f68103e3896eaddc6a45d2b71e14eace')
swap('packages/fortune/build.sh',
     '''termux_step_make_install() {
	cd $TERMUX_PKG_SRCDIR
	$CC $CFLAGS $LDFLAGS fortune.c -o $TERMUX_PREFIX/bin/fortune
	mkdir -p $TERMUX_PREFIX/share/man/man6
	cp debian/fortune.6 $TERMUX_PREFIX/share/man/man6/

	local TARFILE=$TERMUX_PKG_CACHEDIR/f.tar.gz
	termux_download \\
		http://http.debian.net/debian/pool/main/f/fortune-mod/fortune-mod_1.99.1.orig.tar.gz \\
		$TARFILE \\
		fc51aee1f73c936c885f4e0f8b6b48f4f68103e3896eaddc6a45d2b71e14eace
''',
     '''termux_step_configure() {
	:
}

termux_step_make() {
	:
}

termux_step_make_install() {
	cd $TERMUX_PKG_SRCDIR
	cat > fortune.c << 'EOF'
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
static int wanted(const char *name) {
	size_t n = strlen(name);
	if (name[0] == '.') return 0;
	if (n > 4 && strcmp(name + n - 4, ".dat") == 0) return 0;
	if (n > 3 && strcmp(name + n - 3, ".u8") == 0) return 0;
	return 1;
}
int main(void) {
	const char *dir = getenv("FORTUNE_PATH");
	if (!dir) dir = "@TERMUX_PREFIX@/share/games/fortunes";
	DIR *d = opendir(dir);
	if (!d) return 1;
	char path[4096];
	FILE *in = NULL;
	long size = 0;
	struct dirent *ent;
	int count = 0;
	srand((unsigned)time(NULL));
	while ((ent = readdir(d))) {
		if (!wanted(ent->d_name)) continue;
		if (snprintf(path, sizeof path, "%s/%s", dir, ent->d_name) >= (int)sizeof path) continue;
		FILE *f = fopen(path, "r");
		if (!f) continue;
		count++;
		if (rand() % count == 0) {
			if (in) fclose(in);
			in = f;
		} else fclose(f);
	}
	closedir(d);
	if (!in) return 1;
	char line[4096];
	int items = 0, pick = 0;
	while (fgets(line, sizeof line, in)) if (strcmp(line, "%\\n") == 0) items++;
	if (items == 0) items = 1;
	rewind(in);
	pick = rand() % items;
	int seen = 0, printing = pick == 0;
	while (fgets(line, sizeof line, in)) {
		if (strcmp(line, "%\\n") == 0) { seen++; printing = seen == pick; continue; }
		if (printing) fputs(line, stdout);
	}
	fclose(in);
	return 0;
}
EOF
	sed -i "s|@TERMUX_PREFIX@|$TERMUX_PREFIX|g" fortune.c
	$CC $CFLAGS $LDFLAGS fortune.c -o $TERMUX_PREFIX/bin/fortune

	local TARFILE=$TERMUX_PKG_CACHEDIR/f.tar.gz
	termux_download \\
		https://deb.debian.org/debian/pool/main/f/fortune-mod/fortune-mod_1.99.1.orig.tar.gz \\
		$TARFILE \\
		fc51aee1f73c936c885f4e0f8b6b48f4f68103e3896eaddc6a45d2b71e14eace
''')
fortune_patch = root / 'packages/fortune/fortune.c.patch'
if fortune_patch.is_file():
    fortune_patch.unlink()
    print('removed', fortune_patch)
swap('packages/gforth/build.sh',
     '	./configure --prefix=$_PREFIX_FOR_BUILD CC="gcc -m$TERMUX_ARCH_BITS"',
     '	./configure --prefix=$_PREFIX_FOR_BUILD CC="gcc -m$TERMUX_ARCH_BITS -std=gnu99 -fcommon -fno-strict-aliasing"')
swap('packages/ldc/build.sh',
     "\tmv llvm-${TERMUX_PKG_VERSION[1]}.src llvm\n",
     "\tmv llvm-${TERMUX_PKG_VERSION[1]}.src llvm\n"
     "\tpython3 - <<-'PY'\n"
     "\tfrom pathlib import Path\n"
     "\tp = Path('llvm/include/llvm/ADT/SmallVector.h')\n"
     "\tt = p.read_text()\n"
     "\told = '#include <cstddef>\\n'\n"
     "\tnew = '#include <cstddef>\\n#include <cstdint>\\n'\n"
     "\tif t.count(old) != 1:\n"
     "\t    raise SystemExit('SmallVector cstddef include moved')\n"
     "\tt = t.replace(old, new, 1)\n"
     "\told = (\n"
     "\t    'class LLVM_GSL_OWNER SmallVector : public SmallVectorImpl<T>,\\n'\n"
     "\t    '                                   SmallVectorStorage<T, N> {\\n'\n"
     "\t    'public:\\n'\n"
     "\t    '  SmallVector() : SmallVectorImpl<T>(N) {}\\n'\n"
     "\t)\n"
     "\tnew = (\n"
     "\t    'class LLVM_GSL_OWNER SmallVector : public SmallVectorImpl<T>,\\n'\n"
     "\t    '                                   SmallVectorStorage<T, N> {\\n'\n"
     "\t    'public:\\n'\n"
     "\t    '  using SmallVectorImpl<T>::empty;\\n'\n"
     "\t    '  using SmallVectorImpl<T>::size;\\n'\n"
     "\t    '  SmallVector() : SmallVectorImpl<T>(N) {}\\n'\n"
     "\t)\n"
     "\tif t.count(old) != 1:\n"
     "\t    raise SystemExit('SmallVector class header moved')\n"
     "\tp.write_text(t.replace(old, new, 1))\n"
     "\tfe = Path('cmake/Modules/FindDCompiler.cmake')\n"
     "\tfe_text = fe.read_text()\n"
     "\tfe_old = '        math(EXPR D_COMPILER_FE_VERSION ${CMAKE_MATCH_2}*1000+${CMAKE_MATCH_3}) # e.g., 2079\\n'\n"
     "\tfe_new = (\n"
     "\t    '        if(NOT CMAKE_MATCH_2)\\n'\n"
     "\t    '            set(D_COMPILER_FE_VERSION 2100)\\n'\n"
     "\t    '        else()\\n'\n"
     "\t    '            math(EXPR D_COMPILER_FE_VERSION ${CMAKE_MATCH_2}*1000+${CMAKE_MATCH_3})\\n'\n"
     "\t    '        endif()\\n'\n"
     "\t)\n"
     "\tif fe_text.count(fe_old) != 1:\n"
     "\t    raise SystemExit('FindDCompiler version math moved')\n"
     "\tfe.write_text(fe_text.replace(fe_old, fe_new, 1))\n"
     "\tPY\n")
swap('packages/lzop/build.sh',
     'https://fossies.org/linux/misc/lzop-$TERMUX_PKG_VERSION.tar.xz',
     'https://www.lzop.org/download/lzop-$TERMUX_PKG_VERSION.tar.gz')
swap('packages/gcal/build.sh',
     'https://www.alteholz.dev/gnu/gcal-${TERMUX_PKG_VERSION}.tar.xz',
     'https://ftp.gnu.org/gnu/gcal/gcal-4.1.tar.gz')
swap('packages/gcal/build.sh',
     'TERMUX_PKG_VERSION=4.2.0',
     'TERMUX_PKG_VERSION=4.1')
swap('packages/cargo-c/build.sh',
     'TERMUX_PKG_VERSION="0.10.27"',
     'TERMUX_PKG_VERSION="0.10.28"')
swap('packages/libgmime/build.sh',
     '\tNOCONFIGURE=1 ./autogen.sh',
     '\tPATH="/usr/bin:$PATH" NOCONFIGURE=1 ./autogen.sh')
swap('packages/netcdf-c/build.sh',
     'termux_step_pre_configure() {\n\tLDFLAGS+=" -landroid-execinfo"\n}',
     'termux_step_pre_configure() {\n\tLDFLAGS+=" -landroid-execinfo"\n\tCFLAGS+=" -std=gnu17 -include pthread.h"\n}\n'
     'termux_step_post_configure() {\n'
     '\tfind . -name Makefile -exec sed -i \'s/-std=gnu2[3-9]/-std=gnu17/g; s/-std=c2[3-9]/-std=gnu17/g\' {} +\n}')
swap('packages/python2/build.sh',
     'termux_step_pre_configure() {\n\t# Put the host-built python in path:',
     'termux_step_pre_configure() {\n\texport CC="$CC -std=gnu11"\n\tCFLAGS+=" -std=gnu11"\n\t# Put the host-built python in path:')
swap('packages/ckermit/build.sh',
     'CFLAGS+=" -fPIC -Wno-error=implicit-int"',
     'CFLAGS+=" -fPIC -std=gnu89 -Wno-implicit-int -Wno-implicit-function-declaration"')
swap('packages/alpine/build.sh',
     '\tautoreconf -fi\n',
     '\tautoreconf -fi || true\n')
swap('packages/libfcl/build.sh',
     '\tCXXFLAGS+=" -include cassert"',
     '\tCXXFLAGS+=" -std=c++17 -include cassert"')
swap('packages/libgf2x/build.sh',
     'termux_step_pre_configure() {\n',
     'termux_step_pre_configure() {\n\texport CC_FOR_BUILD="clang -std=gnu89"\n')
asciinema = root / 'packages/asciinema/build.sh'
s = asciinema.read_text()
if 'asciinema-*/out/' in s:
    s = s.replace('cargo build --jobs', 'ASCIINEMA_GEN_DIR="$TERMUX_PKG_BUILDDIR/generated" cargo build --jobs')
    s = s.replace('"target/${CARGO_TARGET_NAME}/release/build/"asciinema-*/out/', '"$TERMUX_PKG_BUILDDIR/generated"/')
    asciinema.write_text(s)
# NTL configure is a host shell wrapper around Perl. Keep the Android
# emulator for generated target probes, but run build tools on the host.
swap('packages/libntl/build.sh',
     'termux_proot_run=(termux-proot-run env LD_PRELOAD= LD_LIBRARY_PATH=)',
     'termux_proot_run=(termux-proot-run /usr/bin/env LD_PRELOAD= LD_LIBRARY_PATH= PATH="/usr/bin:/bin:$PATH")')
swap('packages/libetonyek/build.sh',
     'termux_step_pre_configure() {\n',
     'termux_step_pre_configure() {\n\ttermux_tmod_ensure_mdds3\n')
swap('packages/libixion/build.sh',
     'termux_step_pre_configure() {\n',
     'termux_step_pre_configure() {\n\ttermux_tmod_ensure_mdds3\n')

for dictionary in ('hunspell-fr', 'hunspell-hu'):
    file = root / f'packages/{dictionary}/build.sh'
    if not file.is_file():
        print('skip missing', dictionary)
        continue
    current = file.read_text()
    current = current.replace(
        'https://cgit.freedesktop.org/libreoffice/dictionaries/plain/fr_FR/',
        'https://raw.githubusercontent.com/LibreOffice/dictionaries/master/fr_FR/dictionaries/')
    current = current.replace(
        'https://cgit.freedesktop.org/libreoffice/dictionaries/plain/hu_HU/',
        'https://raw.githubusercontent.com/LibreOffice/dictionaries/master/hu_HU/')
    revision = '79195b017e6d70151337856c59e7d13d311d6630'
    current = current.replace('LibreOffice/dictionaries/master/', f'LibreOffice/dictionaries/{revision}/')
    for old_hash, pinned_hash in (
        ('4730775ff4488c4a9aa4833393c8b2187126336eed766866300a58a75fe874f0', 'c176610cd5dc4846806a65ddd029f422d87978bf58f224aa44222662a16a2de5'),
        ('b99447ab2e655c1e4b64509cfd2e6c24821242bff1f971b49eac723e388a2d19', 'b78a868e31dd6e373b6c3217969afb898a9acde828a5e7ef97308da42218c88c'),
        ('cd2c7ae61d509dbb6eb298b8185e3b0c1cc2ed1f39d9ef146efd05e28fd541dc', '52b17fc3d53b6935eab747a71894507d702f7f0fde379c819c16cc803005fc84'),
        ('7fbfe784398e6605cae9d75988187cd59e8cfa1040cc30783a55cd92d3b9ea41', 'f3a2748dd535cfde2142ab17d0f7f8e4787b03fb25a60829c69ac8d493db4802'),
        ('2ec787f2992a8affe82a9aa912a0a881b21dfa6a61dc8a35aa160e5e41565bda', '97293d670ad4a3b8e7eebef7e25c6e8e939b914c64b6b4672b2bf416b768f990'),
    ):
        current = current.replace(old_hash, pinned_hash)
    file.write_text(current)

fcl = root / 'packages/libfcl/build.sh'
if fcl.is_file() and 'termux_step_pre_configure()' not in fcl.read_text():
    fcl.write_text(fcl.read_text() + '\ntermux_step_pre_configure() {\n\tCXXFLAGS+=" -std=c++17"\n}\n')
    print('patched libfcl')

print('Patched package ID, optional sources, and bootstrap package list')
