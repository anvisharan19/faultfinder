# Decisions

| Decision | Other option | Why |
|---|---|---|
| Put a queue between the API and the database | Save directly | A slow or restarting database doesn't stop logs from being accepted |
| Use a Redis stream | A plain Redis list | Batches stay in the stream until they are acknowledged, so a crashed worker loses nothing |
| Let the sender choose each log's ID | Create it in the database | A resend or a repeated read can be recognised and skipped |
| Find incidents with arithmetic | Ask the AI | It is free, instant, and gives the same answer every time |
| Use AI only for the cause, when asked | Use it on every incident | It saves the free limit, and a person is already looking |
| Make the AI quote a real log line | Trust its answer | A confident but invented cause wastes more time than no answer |
| Keep simple rules as a backup | Show an error | The tool works without a key, and the rules give the AI something to be compared with |
| Compare the AI with the rules on unfamiliar messages | Test only on the demo faults | Both got all 8 demo faults right, so that test alone couldn't show whether the AI is useful |
| Don't treat silence as recovery | Close when errors stop | A service that is completely down sends no logs either |
| Draw gaps in the charts | Draw zero | "No data" and "no errors" are different things |
| Block a new fault until the shop recovers | Allow it at any time | Found in testing: the new fault joined the old incident and kept its explanation |
| Ignore logs from before the last incident ended | Always look back one minute | Found in testing: leftover errors from the old fault were blamed for the new one |
| Open above the limit, close below half of it | Use one limit for both | Found in testing: near 5%, one problem kept closing and opening again |
| Plain SQL | An ORM | There are four tables, and the important queries are easier to read as SQL |
