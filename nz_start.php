<?php
// nethely.nz self-heal entry (idempotent). PHP 8.4, exec/system/shell_exec/passthru/popen
// are DISABLED by php.ini; proc_open IS allowed. Kernel hidepid: cannot read other
// processes, so liveness check = kill -0 via proc_open. Backgrounding with "sh -c '... &'"
// is mandatory: a foreground proc_open would hang the HTTP request (proc_close waits).
//
// Files expected in the SAME directory (web root = FTP root):
//   nezha-agent      official static binary v2.4.0 (18,571,426 B, chmod 755)
//   config.yml       panel connection (secret/server/tls/uuid)
//   nz_agent.pid     last spawned pid (written here)
//   nz_agent.log     agent output
// Revive = open http://vip1715.nhely.hu/nz_start.php once. Already running => prints
// "ALREADY RUNNING". Keepalive hits this URL every 20 min from GitHub Actions.

$dir = __DIR__;
header('Content-Type: text/plain; charset=utf-8');

$pid = @trim((string)@file_get_contents($dir . '/nz_agent.pid'));
if ($pid !== '' && ctype_digit($pid)) {
    $alive = false;
    $ph = @proc_open(
        'kill -0 ' . $pid . ' 2>/dev/null && echo yes || echo no',
        [1 => ['pipe', 'w'], 2 => ['pipe', 'w']],
        $pipes, $dir
    );
    if (is_resource($ph)) {
        $alive = trim(fgets($pipes[1])) === 'yes';
        proc_close($ph);
    }
    if ($alive) {
        echo "ALREADY RUNNING pid={$pid} @" . date('c') . "\n";
        exit;
    }
    echo "stale pid {$pid}, respawning...\n";
}

$cmd = 'cd ' . escapeshellarg($dir)
     . ' && ./nezha-agent -c config.yml > nz_agent.log 2>&1 & echo $!';
$ph = @proc_open('sh -c ' . escapeshellarg($cmd), [1 => ['pipe', 'w']], $pipes, $dir);
if (!is_resource($ph)) {
    echo "proc_open FAILED (check disable_functions)\n";
    exit;
}
$newpid = trim(fgets($pipes[1]));
fclose($pipes[1]);
proc_close($ph);
@file_put_contents($dir . '/nz_agent.pid', $newpid);
usleep(800000);
$ok = false;
$ph = @proc_open('kill -0 ' . $newpid . ' 2>/dev/null && echo yes || echo no',
    [1 => ['pipe', 'w']], $pipes, $dir);
if (is_resource($ph)) { $ok = trim(fgets($pipes[1])) === 'yes'; proc_close($ph); }
echo ($ok ? "spawn ok" : "spawn FAILED") . " pid={$newpid} @" . date('c') . "\n";
echo "--- agent log tail ---\n";
echo @substr((string)@file_get_contents($dir . '/nz_agent.log'), -400);
