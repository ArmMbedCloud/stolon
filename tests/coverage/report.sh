#!/usr/bin/env bash
# Merge the counters under /coverage/<set>[,<set>...] and print the report files as a tar stream.
set -euo pipefail
sets=/coverage/${1//,/,/coverage/} out=/tmp/report
mkdir -p "$out"
cd /src
go tool covdata textfmt -i="$sets" -o /tmp/all.txt
# The flush file and the test doubles are outside the scope.
grep -vE '/zz_coverage_flush\.go:|/internal/mock/' /tmp/all.txt > "$out/profile.txt"
go tool cover -func="$out/profile.txt" > "$out/functions.txt"
go tool cover -html="$out/profile.txt" -o "$out/coverage.html"
awk 'NR > 1 { split($1, a, ":"); n = split(a[1], p, "/"); d = a[1]; sub("/" p[n] "$", "", d); key = $1
       if (!(key in s)) { s[key] = $2; pkg[key] = d } if ($3 > 0) hit[key] = 1 }
     END { for (k in s) { t[pkg[k]] += s[k]; all += s[k]; if (k in hit) { c[pkg[k]] += s[k]; cov += s[k] } }
           for (d in t) printf "%-58s %5d of %5d  %5.1f%%\n", d, c[d], t[d], 100 * c[d] / t[d] | "sort"
           close("sort"); printf "%-58s %5d of %5d  %5.1f%%\n", "total", cov, all, 100 * cov / all }' "$out/profile.txt" > "$out/packages.txt"
tar -C "$out" -cf - .
