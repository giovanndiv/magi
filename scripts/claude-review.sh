#!/usr/bin/env bash
# Trigger the @claude review on a PR and wait until the review has really finished.
#
# Usage: scripts/claude-review.sh <PR_NUMBER>
#
# Why not poll comments for "Claude finished": the bot writes that string into its
# placeholder comment too, so a comment poll can stop before any review exists.
# Instead this waits for the claude.yml workflow run started by our comment
# (runs triggered by the bot's own comments are "skipped" and ignored), then flags
# a stub run (expired CLAUDE_CODE_OAUTH_TOKEN: "is_error": true in the log) and
# prints the bot's latest comment.
set -euo pipefail
PR="${1:?usage: $0 <PR_NUMBER>}"

START=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh pr comment "$PR" --body "@claude review" >/dev/null
echo "Review requested on PR #$PR at $START; waiting for the claude.yml run..."

RUN=""
while :; do
  sleep 30
  R=$(gh run list --workflow=claude.yml --limit 20 \
        --json databaseId,createdAt,status,conclusion \
        --jq "[.[] | select(.createdAt >= \"$START\" and .conclusion != \"skipped\")] | last")
  [[ -z "$R" || "$R" == null ]] && continue
  RUN=$(jq -r .databaseId <<<"$R")
  [[ "$(jq -r .status <<<"$R")" == completed ]] && break
done

CONCLUSION=$(gh run view "$RUN" --json conclusion --jq .conclusion)
echo "Run $RUN finished: $CONCLUSION"
if gh run view "$RUN" --log 2>/dev/null | grep -q '"is_error": *true'; then
  echo "WARNING: stub review (\"is_error\": true). The model never ran: check CLAUDE_CODE_OAUTH_TOKEN (see docs/backlog.md)."
  exit 2
fi
echo "--- Review comment ---"
gh pr view "$PR" --json comments --jq '.comments[-1].body'
echo "--- Stopping. ---"
