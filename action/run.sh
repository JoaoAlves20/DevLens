#!/usr/bin/env bash
# The steps of the DevLens action (action.yml, D-127 - D-133): analyze the head, and in a pull
# request also its base, compare them, write the job summary and the comment, and say what fails.
set -euo pipefail

out="${RUNNER_TEMP}/devlens"
rm -rf "${out}" && mkdir -p "${out}"
marker="<!-- devlens -->"

case "${DEVLENS_FAIL_ON}" in
  "" | critical | high | medium | low | info) ;;
  *) echo "::error title=DevLens::fail-on must be critical, high, medium, low, info or empty, not '${DEVLENS_FAIL_ON}'."; exit 1 ;;
esac

options=()
if [ "${DEVLENS_OFFLINE}" = "true" ]; then options+=(--offline); fi

folder="$(cd "${GITHUB_WORKSPACE}/${DEVLENS_PATH}" && pwd)"
echo "::group::Analyze ${DEVLENS_PATH}"
devlens analyze "${folder}" "${options[@]}" \
  -o "${out}/head.json" -o "${out}/head.sarif" -o "${out}/head.md"
echo "::endgroup::"
{
  echo "report=${out}/head.json"
  echo "sarif=${out}/head.sarif"
  echo "score=$(jq -r '.health.score // empty' "${out}/head.json")"
} >> "${GITHUB_OUTPUT}"

comment="${out}/head.md"
if [ -n "${BASE_SHA:-}" ]; then
  # The base of the pull request, analyzed in a worktree of the same repository with the same
  # options; a shallow checkout gets only that commit.
  top="$(git -C "${folder}" rev-parse --show-toplevel)"
  inside="$(realpath --relative-to="${top}" "${folder}")"
  if ! git -C "${top}" cat-file -e "${BASE_SHA}^{commit}" 2> /dev/null; then
    git -C "${top}" fetch --quiet --no-tags --depth=1 origin "${BASE_SHA}"
  fi
  git -C "${top}" worktree add --quiet --detach "${out}/base" "${BASE_SHA}"
  echo "::group::Analyze the base ${BASE_SHA:0:7}"
  devlens analyze "${out}/base/${inside}" "${options[@]}" -o "${out}/base.json"
  echo "::endgroup::"
  git -C "${top}" worktree remove --force "${out}/base"

  devlens compare "${out}/base.json" "${out}/head.json" -o "${out}/comment.md"
  devlens compare "${out}/base.json" "${out}/head.json" -f json > "${out}/compare.json"
  comment="${out}/comment.md"
  order='{"info":0,"low":1,"medium":2,"high":3,"critical":4}'
  {
    echo "change=$(jq -r '.change // empty' "${out}/compare.json")"
    echo "new-findings=$(jq '.new | length' "${out}/compare.json")"
    if [ -n "${DEVLENS_FAIL_ON}" ]; then
      echo "failing=$(jq --argjson order "${order}" --arg at "${DEVLENS_FAIL_ON}" \
        '[.new[] | select($order[.severity] >= $order[$at])] | length' "${out}/compare.json")"
    fi
  } >> "${GITHUB_OUTPUT}"
fi

cat "${comment}" >> "${GITHUB_STEP_SUMMARY}"

if [ -z "${PR_NUMBER:-}" ] || [ "${DEVLENS_COMMENT}" != "true" ]; then
  exit 0
fi
# One comment, found by its marker and updated on each push (D-130). Pull requests from forks
# get a read-only token: the result stays in the job summary.
body="$(printf '%s\n%s' "${marker}" "$(cat "${comment}")")"
api="repos/${GITHUB_REPOSITORY}/issues"
if ! existing="$(gh api --paginate "${api}/${PR_NUMBER}/comments" \
  --jq ".[] | select(.body | startswith(\"${marker}\")) | .id" 2> /dev/null | head -n 1)"; then
  existing=""
fi
if [ -n "${existing}" ]; then
  sent="$(gh api --method PATCH "${api}/comments/${existing}" -f body="${body}" --silent 2>&1)" && exit 0
else
  sent="$(gh api --method POST "${api}/${PR_NUMBER}/comments" -f body="${body}" --silent 2>&1)" && exit 0
fi
echo "::warning title=DevLens::Could not comment on the pull request (${sent:-no answer}); the result is in the job summary. A pull request from a fork has a read-only token, and the workflow needs 'pull-requests: write'."
