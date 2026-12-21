#!/bin/sh
# Build-time metadata only; no server startup or application/deployment reads.
set -eu
test "$#" -eq 1
component=$1
out=/usr/share/doc/threatlens-infrastructure
mkdir -p "$out/licenses" "$out/os-package-legal"

case "$component" in
  postgres)
    server=$(command -v postgres)
    server_version=$(postgres --version | awk '{print $3}')
    test "$server_version" = 16.16
    gosu_version=$(gosu --version)
    gosu_sha256=$(sha256sum "$(command -v gosu)" | awk '{print $1}')
    dpkg-query -W -f='${binary:Package}\t${Version}\t${Architecture}\t${source:Package}\t${source:Version}\n' \
      | LC_ALL=C sort > "$out/os-packages.tsv"
    mkdir -p "$out/licenses/postgresql"
    cp -L /usr/share/doc/postgresql-16/copyright "$out/licenses/postgresql/copyright"
    for copyright in /usr/share/doc/*/copyright; do
      test -f "$copyright" || continue
      package=$(basename "$(dirname "$copyright")")
      mkdir -p "$out/os-package-legal/$package"
      cp -L "$copyright" "$out/os-package-legal/$package/copyright"
    done
    cp -RL /usr/share/common-licenses "$out/os-package-legal/COMMON-LICENSES"
    ;;
  *) exit 1 ;;
esac

sh "$out/build/verify-postgres-source-coverage.sh" "$out/os-packages.tsv" \
  "$out/postgres-source-coverage.tsv" "$out/postgres-source-coverage.json" \
  "linux/$(dpkg --print-architecture)" > "$out/source-coverage-report.json"

server_sha256=$(sha256sum "$server" | awk '{print $1}')
entrypoint_sha256=$(sha256sum /usr/local/bin/docker-entrypoint.sh | awk '{print $1}')
lock_sha256=$(sha256sum "$out/sources.lock.json" | awk '{print $1}')
export component server server_version server_sha256 entrypoint_sha256 lock_sha256 gosu_version gosu_sha256
awk 'function quote(s, i,c,r) {
    r="\""; for(i=1;i<=length(s);i++) {
      c=substr(s,i,1)
      if(c=="\\")r=r"\\\\"; else if(c=="\"")r=r"\\\""
      else if(c=="\n")r=r"\\n"; else if(c=="\r")r=r"\\r"
      else if(c=="\t")r=r"\\t"; else r=r c
    }; return r"\""
  }
  BEGIN {
    print "{"
    print "  \"schema_version\": 1,"
    print "  \"component\": "quote(ENVIRON["component"])","
    print "  \"app_version\": "quote(ENVIRON["APP_VERSION"])","
    print "  \"vcs_ref\": "quote(ENVIRON["VCS_REF"])","
    print "  \"build_date\": "quote(ENVIRON["BUILD_DATE"])","
    print "  \"server_version\": "quote(ENVIRON["server_version"])","
    print "  \"server_binary_path\": "quote(ENVIRON["server"])","
    print "  \"server_binary_sha256\": "quote(ENVIRON["server_sha256"])","
    print "  \"entrypoint_sha256\": "quote(ENVIRON["entrypoint_sha256"])","
    print "  \"gosu_version\": "quote(ENVIRON["gosu_version"])","
    print "  \"gosu_binary_sha256\": "quote(ENVIRON["gosu_sha256"])","
    print "  \"source_lock_sha256\": "quote(ENVIRON["lock_sha256"])","
    print "  \"server_binary_modified_by_threatlens\": false,"
    print "  \"publication_obligations\": \"pending owner review; no legal clearance\""
    print "}"
  }' > "$out/metadata.json"
(cd "$out" && find . -type f ! -path ./files.sha256 -exec sha256sum {} + | LC_ALL=C sort -k2) > "$out/files.sha256"
chmod -R a+rX "$out"
