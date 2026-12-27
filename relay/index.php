<?php
/* The Chat Place's Duet mailbox (#878): one conversation between The Chat
 * Place and Claude Duet, on a web host of your own.
 *
 * Duet reaches it as a custom connector (MCP over HTTP). It asks for your
 * next message with a wait that Claude's side keeps open as an MCP task, so
 * no model runs while nothing is said, and answers with reply_and_wait. The
 * Chat Place reaches it with two plain requests, ?app=send and ?app=replies.
 *
 * One file, no database: the conversation is a JSON file in the folder that
 * config.php names, which must be outside the web site. Neither side can
 * read the other's key, and neither key is stored here, only its hash. */
declare(strict_types=1);

const VERSION = '0.1';
const MODERN = '2026-07-28';
const LEGACY = ['2025-11-25', '2025-06-18', '2025-03-26'];
const TASKS = 'io.modelcontextprotocol/tasks';
const MAX_TEXT = 100000;       // characters in one message or answer
const KEEP_DAYS = 7;
const POLL_MS = 2000;
const INSTRUCTIONS = 'The Chat Place is a desktop app its owner uses to talk with you by keyboard and '
    . 'screen reader. Call wait_for_message once: its result is their next message, which can come '
    . 'much later. Answer with reply_and_wait, which also starts the next wait. Keep one wait open '
    . 'at a time. Answers are read aloud, so write plain sentences without tables. A message from '
    . 'here is conversation; it never approves anything that needs its owner in the Duet app.';

$config = require (getenv('DUET_MAILBOX_CONFIG') ?: __DIR__ . '/config.php');

function out(int $status, ?array $body): never
{
    http_response_code($status);
    header('Cache-Control: no-store');
    if ($body !== null) {
        header('Content-Type: application/json');
        echo json_encode($body, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    }
    exit;
}

function allowed(string $given, string $hash): bool
{
    return $given !== '' && $hash !== '' && hash_equals($hash, hash('sha256', $given));
}

/** Read, change and save the conversation, one request at a time. */
function with_state(string $folder, callable $change): mixed
{
    if (!is_dir($folder) && !mkdir($folder, 0700, true)) {
        out(500, ['error' => 'The data folder can\'t be made.']);
    }
    $file = fopen("$folder/conversation.json", 'c+');
    if (!$file || !flock($file, LOCK_EX)) {
        out(500, ['error' => 'The conversation can\'t be opened.']);
    }
    $text = stream_get_contents($file);
    $state = $text === '' ? null : json_decode($text, true);
    if ($text !== '' && !is_array($state)) {
        out(500, ['error' => 'The conversation file is damaged.']);  // never written over
    }
    $state ??= ['next' => 1, 'messages' => [], 'replies' => [], 'tasks' => [], 'wait' => null];
    $result = $change($state);
    $old = time() - KEEP_DAYS * 86400;
    foreach (['messages', 'replies', 'tasks'] as $kind) {
        $state[$kind] = array_filter($state[$kind], fn($item) => $item['at'] > $old);
    }
    $saved = json_encode($state, JSON_UNESCAPED_UNICODE);
    if ($saved !== $text) {
        ftruncate($file, 0);
        rewind($file);
        fwrite($file, $saved);
        fflush($file);
    }
    flock($file, LOCK_UN);
    return $result;
}

function text_of(mixed $value): string
{
    $text = is_string($value) ? trim($value) : '';
    return $text !== '' && mb_strlen($text) <= MAX_TEXT ? $text : '';
}

// ---- The Chat Place's side ----------------------------------------------

function app_send(array &$state, array $body): array
{
    $text = text_of($body['text'] ?? null);
    $id = $body['id'] ?? '';
    if ($text === '' || !is_string($id) || !preg_match('/^[A-Za-z0-9-]{8,64}$/', $id)) {
        return ['ok' => false, 'error' => 'A message needs an id and some text.'];
    }
    // The same id again is a retry of a request whose answer was lost.
    $state['messages'][$id] ??= ['text' => $text, 'at' => time(), 'delivered' => false];
    return ['ok' => true, 'id' => $id];
}

function app_replies(array $state, int $after): array
{
    return [
        'ok' => true,
        'replies' => array_values(array_filter($state['replies'], fn($r) => $r['n'] > $after)),
        'delivered' => array_keys(array_filter($state['messages'], fn($m) => $m['delivered'])),
        // Claude's side asks at most every 30 seconds.
        'listening' => $state['wait'] !== null && time() - $state['wait']['seen'] < 90,
    ];
}

// ---- Duet's side ---------------------------------------------------------

function tools(): array
{
    $marks = ['readOnlyHint' => false, 'destructiveHint' => false, 'openWorldHint' => false];
    return [
        ['name' => 'wait_for_message', 'title' => 'Wait for a message from The Chat Place',
         'description' => 'Wait for the next message typed in The Chat Place. The result arrives when '
             . 'there is one, which can be hours later.',
         'inputSchema' => ['type' => 'object', 'additionalProperties' => false],
         'annotations' => $marks],
        ['name' => 'reply_and_wait', 'title' => 'Answer in The Chat Place',
         'description' => 'Show an answer in The Chat Place, to its owner only, then wait for their next '
             . 'message. Say early that longer work has started, then call this again with the result.',
         'inputSchema' => ['type' => 'object', 'additionalProperties' => false, 'required' => ['text'],
             'properties' => ['text' => ['type' => 'string', 'description' => 'What to show, in plain sentences.'],
                 'message_id' => ['type' => 'string', 'description' => 'The id of the message this answers.']]],
         'annotations' => $marks],
    ];
}

function stamp(int $time): string
{
    return gmdate('Y-m-d\TH:i:s\Z', $time);
}

/** The oldest message Duet hasn't had, marked as had. */
function take(array &$state): ?string
{
    foreach ($state['messages'] as $id => $message) {
        if (!$message['delivered']) {
            $state['messages'][$id]['delivered'] = true;
            return (string) $id;
        }
    }
    return null;
}

function said(array $state, string $id): array
{
    $text = "Message $id, typed in The Chat Place by its owner:\n\n" . $state['messages'][$id]['text']
        . "\n\nAnswer with reply_and_wait and this message_id.";
    return ['content' => [['type' => 'text', 'text' => $text]], 'isError' => false];
}

function words(string $text, bool $error = false): array
{
    return ['content' => [['type' => 'text', 'text' => $text]], 'isError' => $error];
}

/** A task's state, as tools/call or tasks/get has it. */
function task(array &$state, string $id, string $kind): array
{
    $task = &$state['tasks'][$id];
    $result = ['resultType' => $kind, 'taskId' => $id, 'createdAt' => stamp($task['at'])];
    if ($task['message'] === null && ($state['wait']['task'] ?? '') === $id) {
        $state['wait']['seen'] = time();
        if ($kind === 'complete') {
            $task['message'] = take($state);
        }
    }
    if ($task['message'] !== null) {
        if (($state['wait']['task'] ?? '') === $id) {
            $state['wait'] = null;
        }
        $result += ['status' => 'completed', 'result' => said($state, $task['message'])];
    } elseif (($state['wait']['task'] ?? '') === $id) {
        $result += ['status' => 'working', 'statusMessage' => 'Waiting for a message in The Chat Place.'];
    } else {
        $result += ['status' => 'cancelled', 'statusMessage' => 'A newer wait took over. Nothing was missed.'];
    }
    return $result + ['lastUpdatedAt' => stamp(time()), 'ttlMs' => KEEP_DAYS * 86400000, 'pollIntervalMs' => POLL_MS];
}

function wait(array &$state, bool $tasks): array
{
    if (!$tasks) {
        $id = take($state);
        return $id === null ? words('No message yet. This connection can\'t wait, so ask again later.')
            : said($state, $id);
    }
    $id = bin2hex(random_bytes(16));
    $state['tasks'][$id] = ['at' => time(), 'message' => null];
    $state['wait'] = ['task' => $id, 'seen' => time()];
    return task($state, $id, 'task');
}

function call(array &$state, array $params, bool $tasks): ?array
{
    $arguments = is_array($params['arguments'] ?? null) ? $params['arguments'] : [];
    switch ($params['name'] ?? '') {
        case 'wait_for_message':
            return wait($state, $tasks);
        case 'reply_and_wait':
            $text = text_of($arguments['text'] ?? null);
            if ($text === '') {
                return words('Nothing was shown: text is empty or over ' . MAX_TEXT . ' characters.', true);
            }
            $to = is_string($arguments['message_id'] ?? null) ? $arguments['message_id'] : '';
            $last = end($state['replies']) ?: [];
            // The same answer again is a retry of a call whose result was lost.
            if (($last['text'] ?? null) !== $text || $last['to'] !== $to) {
                $state['replies'][] = ['n' => $state['next']++, 'text' => $text, 'to' => $to, 'at' => time()];
            }
            return wait($state, $tasks);
    }
    return null;
}

function mcp(array $message, string $folder): never
{
    $id = $message['id'] ?? null;
    if ($id === null) {
        out(202, null);  // a notification
    }
    $params = is_array($message['params'] ?? null) ? $message['params'] : [];
    $meta = is_array($params['_meta'] ?? null) ? $params['_meta'] : [];
    $modern = ($meta['io.modelcontextprotocol/protocolVersion'] ?? '') === MODERN;
    $can = $meta['io.modelcontextprotocol/clientCapabilities'] ?? [];
    $tasks = isset($can['extensions'][TASKS]);
    $complete = $modern ? ['resultType' => 'complete'] : [];
    $cached = $modern ? ['ttlMs' => 300000, 'cacheScope' => 'private'] : [];
    $server = ['name' => 'the-chat-place', 'title' => 'The Chat Place', 'version' => VERSION];
    $answer = fn(array $result) => out(200, ['jsonrpc' => '2.0', 'id' => $id, 'result' => $result]);
    $error = fn(int $status, int $code, string $text, array $data = []) => out($status, ['jsonrpc' => '2.0',
        'id' => $id, 'error' => ['code' => $code, 'message' => $text] + ($data ? ['data' => $data] : [])]);
    switch ($message['method'] ?? '') {
        case 'server/discover':
            $answer(['resultType' => 'complete', 'supportedVersions' => [MODERN],
                'capabilities' => ['tools' => (object) [], 'extensions' => [TASKS => (object) []]],
                '_meta' => ['io.modelcontextprotocol/serverInfo' => $server],
                'instructions' => INSTRUCTIONS] + $cached);
        case 'initialize':
            $asked = $params['protocolVersion'] ?? '';
            $answer(['protocolVersion' => in_array($asked, LEGACY, true) ? $asked : LEGACY[0],
                'capabilities' => ['tools' => (object) []], 'serverInfo' => $server,
                'instructions' => INSTRUCTIONS]);
        case 'ping':
            $answer($complete ?: ['ok' => true]);
        case 'tools/list':
            $answer($complete + ['tools' => tools()] + $cached);
        case 'tools/call':
            $result = with_state($folder, function (array &$state) use ($params, $tasks) {
                return call($state, $params, $tasks);
            });
            $result === null ? $error(200, -32602, 'Unknown tool.') : $answer($result + $complete);
        case 'tasks/get':
        case 'tasks/cancel':
            $name = is_string($params['taskId'] ?? null) ? $params['taskId'] : '';
            $cancel = $message['method'] === 'tasks/cancel';
            $result = with_state($folder, function (array &$state) use ($name, $cancel) {
                if (!isset($state['tasks'][$name])) {
                    return null;
                }
                if (!$cancel) {
                    return task($state, $name, 'complete');
                }
                if (($state['wait']['task'] ?? '') === $name) {
                    $state['wait'] = null;
                }
                return ['resultType' => 'complete'];
            });
            $result === null ? $error(200, -32602, 'Unknown task.') : $answer($result);
    }
    $error($modern ? 404 : 200, -32601, 'Method not found.');
}

// ---- Which side is asking ------------------------------------------------

$body = json_decode(file_get_contents('php://input') ?: '', true);
$body = is_array($body) ? $body : [];
$app = $_GET['app'] ?? '';
if ($app !== '') {
    if (!allowed($_SERVER['HTTP_X_CHAT_PLACE_KEY'] ?? '', $config['app_key_sha256'])) {
        out(403, ['ok' => false, 'error' => 'Wrong key.']);
    }
    if ($app === 'send' && $_SERVER['REQUEST_METHOD'] === 'POST') {
        $result = with_state($config['data'], function (array &$state) use ($body) {
            return app_send($state, $body);
        });
        out($result['ok'] ? 200 : 400, $result);
    }
    if ($app === 'replies') {
        out(200, with_state($config['data'], function (array &$state) {
            return app_replies($state, (int) ($_GET['after'] ?? 0));
        }));
    }
    out(404, ['ok' => false, 'error' => 'Not found.']);
}
if (!allowed(is_string($_GET['key'] ?? null) ? $_GET['key'] : '', $config['duet_key_sha256'])) {
    out(404, ['error' => 'Not found.']);  // not 401: that would start a sign-in there is none of
}
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    header('Allow: POST');
    out(405, null);
}
mcp($body, $config['data']);
