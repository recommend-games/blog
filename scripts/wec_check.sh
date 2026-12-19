#!/usr/bin/env bash
# Scan a built site with the EDPS's Website Evidence Collector (WEC) and fail
# if any page makes a third-party request or sets a cookie, localStorage or
# a tracking beacon. Used by the `privacy` CI job; see "No third-party
# requests" in README.md.
#
# Usage: scripts/wec_check.sh <site-dir> <output-dir>
#
# <site-dir> must be built for http://localhost:$PORT/ (hugo --baseURL), or
# its absolute links would point at the live site. Each page is scanned on
# its own, so the set is fixed: WEC's own crawl picks extra pages at random.
#
# Environment:
#   WEC               the WEC command (default: website-evidence-collector)
#   WEC_BROWSER_ARGS  extra Chrome arguments, e.g. --no-sandbox in a container
#   PORT              port to serve <site-dir> on (default: 8000)

set -euo pipefail

site=${1:?usage: $0 <site-dir> <output-dir>}
out=${2:?usage: $0 <site-dir> <output-dir>}
wec=${WEC:-website-evidence-collector}
port=${PORT:-8000}
base="http://localhost:${port}"

# One page per kind of content that loads something: the home page, the BGG
# plays image (About), each Bokeh version still in use, YouTube posters,
# KaTeX, a taxonomy page and the 404 page.
pages=(
	/
	/page/about/
	/page/donations/
	/categories/
	/posts/what-makes-kennerspiel/
	/posts/world-of-board-games/
	/posts/rules-ratio/
	/posts/susd-effect-2/
	/posts/spiel-des-jahres-2026-predictions-part-2/
	/posts/visualising-riemann-hypothesis/
	/404.html
)

for page in "${pages[@]}"; do
	if [[ ! -e "${site}${page%/}" && ! -e "${site}${page}index.html" ]]; then
		echo "error: ${page} is not in ${site}" >&2
		exit 1
	fi
done

python3 -m http.server "$port" --bind 127.0.0.1 --directory "$site" >/dev/null 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for _ in $(seq 50); do
	curl -fsS -o /dev/null "${base}/" 2>/dev/null && break
	sleep 0.2
done

mkdir -p "$out"
failed=0
for page in "${pages[@]}"; do
	name=$(echo "$page" | tr -c 'a-zA-Z0-9\n-' '_' | sed 's/^_*//; s/_*$//')
	name=${name:-home}
	echo "--- ${page}"
	# -f: WEC takes only URLs under the scanned page as first party, so the
	# site's own CSS and JS would count as third party on every subpage.
	status=0
	# shellcheck disable=SC2086 # WEC_BROWSER_ARGS is a list of arguments
	"$wec" "${base}${page}" -f "${base}/" -o "${out}/${name}" --overwrite --no-pdf --no-screenshots \
		-- ${WEC_BROWSER_ARGS:-} >"${out}/${name}.log" 2>&1 || status=$?
	# The browser profile WEC leaves behind is most of the output's files and
	# says nothing about the page.
	rm -rf "${out}/${name}/browser-profile"
	if [[ "$status" -ne 0 ]]; then
		echo "WEC failed on ${page}; see ${out}/${name}.log" >&2
		failed=1
		continue
	fi
	report="${out}/${name}/inspection.json"
	# Everything that must be empty, by kind, and the number of findings.
	findings=$(jq -c '{
		failed_pages: .failed_pages,
		third_party_requests: .hosts.requests.thirdParty,
		cookies: .cookies,
		local_storage: .localStorage,
		beacons: .beacons
	} | with_entries(select(.value | length > 0))' "$report")
	if [[ "$findings" != "{}" ]]; then
		echo "FAIL ${page}: ${findings}" >&2
		failed=1
	else
		echo "ok"
	fi
done

exit "$failed"
