B='https://asi-swarm-coordinator.23m229.workers.dev'
H='User-Agent: ASI-Swarm-Agent/1.0'
CT='Content-Type: application/json'
echo "=== status ==="; curl -s --noproxy '*' --max-time 18 "$B/status" -H "$H"; echo
echo "=== register ==="; curl -s --noproxy '*' --max-time 18 -X POST "$B/register" -H "$CT" -H "$H" -d '{"agentId":"do-test-1","capabilities":["reasoning","coding","math","research","verification"],"endpoint":"https://x/y"}'; echo
echo "=== submit ==="; curl -s --noproxy '*' --max-time 18 -X POST "$B/submit_task" -H "$CT" -H "$H" -d '{"id":"do-task-1","description":"DO test task","requiredCapabilities":["reasoning"]}'; echo
echo "=== pull ==="; curl -s --noproxy '*' --max-time 18 "$B/pull_task?agentId=do-test-1" -H "$H" | head -c 250; echo
echo "=== push ==="; curl -s --noproxy '*' --max-time 18 -X POST "$B/push_result" -H "$CT" -H "$H" -d '{"agentId":"do-test-1","taskId":"do-task-1","result":"DO_FULL_PIPELINE_OK_98765"}'; echo
echo "=== stats ==="; curl -s --noproxy '*' --max-time 18 "$B/stats" -H "$H"; echo
echo "=== release test ==="; curl -s --noproxy '*' --max-time 18 -X POST "$B/release_task" -H "$CT" -H "$H" -d '{"taskId":"do-task-1","agentId":"do-test-1"}'; echo
