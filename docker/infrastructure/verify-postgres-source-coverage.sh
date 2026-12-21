#!/bin/sh
# Verify the final package inventory against the retained, bounded source map.
set -eu
test "$#" -eq 4
inventory=$1
coverage=$2
json=$3
platform=$4
case "$platform" in linux/amd64|linux/arm64) ;; *) exit 1 ;; esac
for path in "$inventory" "$coverage" "$json"; do
    if test ! -f "$path" || test -L "$path"; then
        printf '%s\n' 'Source coverage inputs must be regular files' >&2
        exit 1
    fi
done
umask 077
temporary=$(mktemp -d)
trap 'rm -rf "$temporary"' EXIT
trap 'exit 1' HUP INT TERM
export LC_ALL=C
awk -F '\t' -v platform="$platform" -v pairs="$temporary/covered" -v selected="$temporary/hash" '
  BEGIN { OFS="\t" }
  $1=="inventory" {
    if(NF!=3 || ($2!="linux/amd64" && $2!="linux/arm64") || seen[$2]++ || length($3)!=64 || $3~/[^0-9a-f]/) bad=1
    inventories++; if($2==platform) hash=$3; next
  }
  $1=="source" {
    if(NF!=3 || $2!~/^[a-z0-9][a-z0-9+.-]*$/ || $3!~/^[!-~]+$/ || sources[$2 SUBSEP $3]++) bad=1
    print $2,$3 > pairs; count++; next
  }
  { bad=1 }
  END { if(bad || inventories!=2 || !count || hash=="") exit 1; print hash > selected }
' "$coverage" || { printf '%s\n' 'Invalid PostgreSQL source coverage TSV' >&2; exit 1; }
expected=$(cat "$temporary/hash")
actual=$(sha256sum "$inventory" | awk '{print $1}')
if test "$actual" != "$expected"; then
    printf '%s\n' 'PostgreSQL package inventory differs from the covered platform' >&2
    exit 1
fi
awk -F '\t' -v arch="${platform#linux/}" 'BEGIN { OFS="\t" }
  NF!=5 || $1=="" || $2!~/^[!-~]+$/ || ($3!=arch && $3!="all") || $4!~/^[a-z0-9][a-z0-9+.-]*$/ || $5!~/^[!-~]+$/ { bad=1 }
  { print $4,$5 }
  END { if(bad || NR==0) exit 1 }
' "$inventory" > "$temporary/actual-unsorted" || { printf '%s\n' 'Invalid PostgreSQL package inventory fields' >&2; exit 1; }
sort -u "$temporary/actual-unsorted" > "$temporary/actual"
sort "$temporary/covered" > "$temporary/expected"
comm -23 "$temporary/actual" "$temporary/expected" > "$temporary/missing"
if test -s "$temporary/missing"; then
    printf '%s\n' 'PostgreSQL package sources are not completely covered' >&2
    exit 1
fi
json_sha256=$(sha256sum "$json" | awk '{print $1}')
tsv_sha256=$(sha256sum "$coverage" | awk '{print $1}')
count=$(wc -l < "$temporary/actual" | tr -d '[:space:]')
printf '{"schema_version":1,"covered":true,"platform":"%s","inventory_sha256":"%s","source_tuple_count":%s,"coverage_json_sha256":"%s","coverage_tsv_sha256":"%s"}\n' \
    "$platform" "$actual" "$count" "$json_sha256" "$tsv_sha256"
