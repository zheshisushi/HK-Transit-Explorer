# Statistics and evaluation

Operator route counts use `COUNT(DISTINCT route_id)` and coverage counts use `COUNT(DISTINCT stop_id)`. Joint routes belong to each participating operator through RouteOperator.

The snapshot contains 1,607 distinct routes and 1,736 route/operator associations. The difference of 129 represents additional operator associations, not additional distinct routes.

Busy-stop rankings use distinct route IDs; branch counts are reported separately. Stop reverse lookups deduplicate by route and branch.

See [evaluation](../docs/EVALUATION.md) for correctness checks, benchmark methodology, recorded results and limitations.
