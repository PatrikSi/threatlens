#!/bin/sh
# Read imported metadata as data. Never source recipes or interpolate package text as commands.
set -eu

if [ "$#" -ne 1 ]; then
  echo "usage: $0 <image-compliance-directory>" >&2
  exit 2
fi
documentation_dir=$1
task_directory=$(mktemp -d)
trap 'rm -rf "$task_directory"' EXIT HUP INT TERM
case "$(apk --print-arch)" in
  x86_64) source_platform=linux/amd64 ;;
  aarch64) source_platform=linux/arm64 ;;
  *) echo "Unsupported source coverage platform" >&2; exit 1 ;;
esac

(
  cd "$documentation_dir"
  sha256sum -c source-materials.sha256
)
expected_inventory=$(awk -F '\t' -v platform="$source_platform" '$1 == platform { print $2 }' "$documentation_dir/source-inventories.tsv")
test "${#expected_inventory}" -eq 64
observed_inventory=$(sha256sum /lib/apk/db/installed | awk '{ print $1 }')
test "$expected_inventory" = "$observed_inventory"

awk -v platform="$source_platform" 'BEGIN { RS=""; FS="\n"; OFS="\t" }
{
  package=""; version=""; origin=""; commit=""; license=""
  for (i=1; i<=NF; i++) {
    if ($i ~ /^P:/) package=substr($i,3)
    else if ($i ~ /^V:/) version=substr($i,3)
    else if ($i ~ /^o:/) origin=substr($i,3)
    else if ($i ~ /^c:/) commit=substr($i,3)
    else if ($i ~ /^L:/) license=substr($i,3)
  }
  if (license ~ /(^|[^A-Za-z])(AGPL|GPL|LGPL|MPL)-/) print platform,package,version,origin,commit,license
}' /lib/apk/db/installed | LC_ALL=C sort > "$task_directory/actual"
awk -F '\t' -v platform="$source_platform" '$1 == platform { print }' "$documentation_dir/source-coverage.tsv" | LC_ALL=C sort > "$task_directory/expected"
test -s "$task_directory/expected"
cmp "$task_directory/actual" "$task_directory/expected"

while IFS= read -r notice; do
  test -n "$notice"
  test -r "$documentation_dir/$notice"
  test -s "$documentation_dir/$notice"
done < "$documentation_dir/source-notice-paths.txt"
