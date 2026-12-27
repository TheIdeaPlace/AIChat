<?php
// Copy to config.php beside index.php. Two different random keys: Duet's goes
// in the connector's address (...index.php?key=...), The Chat Place's in its
// settings. Only their SHA-256 hashes belong here.
return [
    'duet_key_sha256' => '',
    'app_key_sha256' => '',
    // A folder outside the web site, so the conversation can't be opened in a browser.
    'data' => '/home/YOU/duet-mailbox',
];
