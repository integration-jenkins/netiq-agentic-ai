package com.netiq.chatbot; // change to a package your application scans

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpSession;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * Forwards /chatbot/v1/... to the Python chatbot. The browser only talks to this application.
 * The chatbot session is created from the user's NETIQ cookie and kept server-side.
 */
@RestController
public class ChatbotGatewayController {

    private static final String SESSION_KEY = "chatbot.sessionId";
    // Only these paths are forwarded. Debug, login and model endpoints stay private.
    private static final Pattern ALLOWED = Pattern.compile(
            "/v1/(conversations(/[\\w.-]+(/messages)?)?"
            + "|results/[\\w.-]+"
            + "|export(/[\\w.-]+)?"
            + "|metadata/(circles|domains|reports(/[\\w.-]+)?))");
    private static final Pattern SESSION_ID = Pattern.compile("\"session_id\"\\s*:\\s*\"([^\"]+)\"");

    // HTTP/1.1: uvicorn does not accept Java's default HTTP/2 upgrade reliably.
    private final HttpClient http = HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofSeconds(5))
            .build();

    @Value("${chatbot.base-url:http://127.0.0.1:8000}")
    private String baseUrl;

    @RequestMapping("/chatbot/**")
    public ResponseEntity<byte[]> forward(HttpServletRequest request,
                                          @RequestBody(required = false) byte[] body)
            throws IOException, InterruptedException {
        String path = request.getRequestURI()
                .substring(request.getContextPath().length() + "/chatbot".length());
        if (!ALLOWED.matcher(path).matches() || path.contains("..")) {
            return ResponseEntity.notFound().build();
        }
        if (request.getUserPrincipal() == null) {
            return ResponseEntity.status(401).build();
        }
        String query = request.getQueryString();
        URI target = URI.create(baseUrl + path + (query == null ? "" : "?" + query));

        HttpSession session = request.getSession();
        String chatSession = (String) session.getAttribute(SESSION_KEY);
        boolean fresh = chatSession == null;
        if (fresh) {
            chatSession = startSession(request, session);
        }
        if (chatSession == null) {
            return ResponseEntity.status(401).build();
        }
        HttpResponse<byte[]> reply = send(request, target, body, chatSession);
        if (reply.statusCode() == 401 && !fresh) { // chatbot session idled out: start a new one once
            chatSession = startSession(request, session);
            if (chatSession == null) {
                return ResponseEntity.status(401).build();
            }
            reply = send(request, target, body, chatSession);
        }

        HttpHeaders headers = new HttpHeaders();
        for (String name : new String[] {"Content-Type", "Content-Disposition", "X-Correlation-ID"}) {
            reply.headers().firstValue(name).ifPresent(value -> headers.set(name, value));
        }
        return ResponseEntity.status(reply.statusCode()).headers(headers).body(reply.body());
    }

    private String startSession(HttpServletRequest request, HttpSession session)
            throws IOException, InterruptedException {
        String cookie = request.getHeader("Cookie");
        if (cookie == null) {
            return null;
        }
        HttpRequest call = HttpRequest.newBuilder(URI.create(baseUrl + "/v1/session/netiq"))
                .timeout(Duration.ofSeconds(30))
                .header("Cookie", cookie)
                .POST(HttpRequest.BodyPublishers.noBody())
                .build();
        HttpResponse<String> reply = http.send(call, HttpResponse.BodyHandlers.ofString());
        Matcher match = SESSION_ID.matcher(reply.body());
        if (reply.statusCode() != 200 || !match.find()) {
            session.removeAttribute(SESSION_KEY);
            return null;
        }
        session.setAttribute(SESSION_KEY, match.group(1));
        return match.group(1);
    }

    private HttpResponse<byte[]> send(HttpServletRequest request, URI target, byte[] body, String chatSession)
            throws IOException, InterruptedException {
        HttpRequest.Builder call = HttpRequest.newBuilder(target)
                .timeout(Duration.ofSeconds(120)) // local model answers can be slow
                .header("X-Session-ID", chatSession)
                .method(request.getMethod(), body == null
                        ? HttpRequest.BodyPublishers.noBody()
                        : HttpRequest.BodyPublishers.ofByteArray(body));
        String type = request.getContentType();
        if (type != null) {
            call.header("Content-Type", type);
        }
        return http.send(call.build(), HttpResponse.BodyHandlers.ofByteArray());
    }
}
