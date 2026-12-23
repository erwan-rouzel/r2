// Run inside the research image when the images are updated: the browser tool opens a page, reads it and prints it to a
// PDF, with Chrome's own sandbox on and the options that a research uses (session in agent/research.py).
const { spawn } = require('child_process');
const fs = require('fs');
const http = require('http');

const out = fs.mkdtempSync('/tmp/check-');
const child = spawn('playwright-mcp', ['--headless', '--isolated', '--sandbox', '--executable-path', '/usr/bin/chromium',
  '--output-dir', out, '--caps', 'pdf'], { stdio: ['pipe', 'pipe', 'inherit'], cwd: out });
const waiting = {};
let buffer = '', last = 0;
child.stdout.on('data', (data) => {
  buffer += data;
  for (let i; (i = buffer.indexOf('\n')) >= 0; buffer = buffer.slice(i + 1)) {
    const line = buffer.slice(0, i).trim();
    if (line) { const m = JSON.parse(line); if (waiting[m.id]) waiting[m.id](m); }
  }
});
const call = (method, params) => new Promise((resolve) => {
  waiting[++last] = resolve;
  child.stdin.write(JSON.stringify({ jsonrpc: '2.0', id: last, method, params }) + '\n');
});
const end = (code, text) => { console.log(text); child.kill(); process.exit(code); };
const tool = async (name, args) => {
  const r = await call('tools/call', { name, arguments: args });
  const text = JSON.stringify(r.result || r.error);
  if (!r.result || r.result.isError) end(1, `${name} failed: ${text.slice(0, 600)}`);
  return text;
};
setTimeout(() => end(1, 'the browser did not answer in time'), 80000);
const server = http.createServer((_, res) => res.end('<title>check</title><h1 id=t></h1><script>t.textContent=6*7</script>'));
server.listen(0, '127.0.0.1', async () => {
  await call('initialize', { protocolVersion: '2025-03-26', capabilities: {}, clientInfo: { name: 'check', version: '1' } });
  child.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n');
  await tool('browser_navigate', { url: `http://127.0.0.1:${server.address().port}/` });
  if (!(await tool('browser_snapshot', {})).includes('42')) end(1, 'the page was not read');
  await tool('browser_pdf_save', { filename: 'a.pdf' });
  const pdf = fs.readFileSync(`${out}/a.pdf`);
  if (!pdf.subarray(0, 5).equals(Buffer.from('%PDF-'))) end(1, 'no PDF was made');
  end(0, 'browser: page read, PDF made');
});
