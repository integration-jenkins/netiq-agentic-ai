# NETIQ chatbot: Java integration

Share with the Java team: this file, `ChatbotGatewayController.java` and `../openapi/openapi.json`.

## Setup
1. Add the controller to the Java application (Spring Boot 3; use `javax` instead of `jakarta` on 2).
2. Java: set `chatbot.base-url` (default `http://127.0.0.1:8000`).
3. Chatbot `.env`: `NETIQ_API_BASE_URL` = Java application URL, including any context path.
4. Java: `GET /auth/me` returns the logged-in user's username, role, permissions and circleList.
   Another path: set `NETIQ_USERINFO_PATH`. An empty or missing circleList means ALL circles.
5. If CSRF protection is on, send the token with POST requests.

## API (frontend calls the Java app; prefix its context path if any)
| Purpose | Method and path |
|---|---|
| New chat | POST /chatbot/v1/conversations |
| Ask | POST /chatbot/v1/conversations/{conversation_id}/messages |
| List / open chats | GET /chatbot/v1/conversations, GET /chatbot/v1/conversations/{conversation_id} |
| More rows | GET /chatbot/v1/results/{result_id} |
| Excel | POST /chatbot/v1/export, GET /chatbot/v1/export/{file_id} |

Question body: `{"question": "Show RAN sites in Delhi", "circle": "DL", "page_size": 50}`

The gateway creates the chatbot session itself (POST /v1/session/netiq with the user's cookie,
then the `X-Session-ID` header). Calling the chatbot directly means doing those two steps.

## Guardrails
- One read-only SELECT per query, checked by the SQL guard; circle access enforced; row and time limits.
- The Oracle account check now ignores: ANALYZE ANY DICTIONARY, CREATE ANY JOB, CREATE ANY PROCEDURE,
  CREATE ANY TABLE, EXECUTE ANY CLASS, EXECUTE ANY PROGRAM. These weaken the account; ask the DBA
  to review and revoke them from PUBLIC. It also accepts two tables the account owns: API_DETAIL_DATA
  and TEMP_ROUTEINFO_DATA. Any other table, privilege or write grant still stops every query.

## Before deploying
- Only the Java server may reach port 8000 (`/auth/debug/*` has no authentication).
- Do not integrate through `/v1/chat`: it does not use the NETIQ user's identity.
- Run one chatbot process (login sessions are in memory).
