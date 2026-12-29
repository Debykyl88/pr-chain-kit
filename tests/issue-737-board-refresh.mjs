import {createServer} from 'node:http';
import {mkdir, mkdtemp, readFile, rm} from 'node:fs/promises';
import {spawn} from 'node:child_process';
import {dirname, resolve} from 'node:path';

const root = resolve(import.meta.dirname, '..');
const boardRoot = resolve(root, 'chain/board');
const screenshot = resolve(root, 'docs/images/issue-737-board-refresh.png');
const pull = title => ({
  n: 737, title, author: 'builder', branch: 'fix/737', draft: false, state: 'OPEN', merge: 'CLEAN', review: 'APPROVED',
  labels: [], at: new Date().toISOString(), add: 1, rem: 0, files: 1, ok: 0, fail: 0, wait: 0, chain: '', head: 'a'.repeat(40),
});
const issue = title => ({
  n: 737, title, state: 'OPEN', reason: '', labels: [], who: [], at: new Date().toISOString(), created: new Date().toISOString(),
  closed: null, prs: [], chain: '', chain_why: '', tok: 0, usd: 0,
});
let listRequests = 0;
let githubReads = 0;
let switchScenario = false;
let slowScenario = false;
let slowPrRequests = 0;
let slowIssueRequests = 0;
let issueListRequests = 0;
let slowPrReady = false;
let slowIssueReady = false;
let stateRequests = {};
const server = createServer(async (req, res) => {
  const pathname = new URL(req.url, 'http://localhost').pathname;
  const send = (type, body) => { res.writeHead(200, {'content-type': type}); res.end(body); };
  if (pathname === '/prs' || pathname === '/issues') {
    const page = pathname.slice(1);
    const html = await readFile(resolve(boardRoot, `${page}.html`), 'utf8');
    return send('text/html', page === 'prs' && switchScenario ? `${html}<script>setTimeout(()=>document.querySelector('#sw a[data-s="closed"]').click(),3500)</script>` : html);
  }
  if (pathname === '/cache.js') {
    return send('text/javascript', (await readFile(resolve(boardRoot, 'cache.js'), 'utf8'))
      .replace('__BOARD_REPO_SCOPE__', '"example/repo"'));
  }
  if (['/actions.js', '/runs.js', '/repo.js', '/upgrade.js'].includes(pathname)) {
    return send('text/javascript', await readFile(resolve(boardRoot, pathname.slice(1)), 'utf8'));
  }
  if (pathname === '/api/actions') return send('application/json', '[]');
  if (pathname === '/api/repo') return send('application/json', JSON.stringify({repo: 'example/repo'}));
  if (pathname === '/api/prs') {
    listRequests++;
    if (switchScenario) {
      const state = new URL(req.url, 'http://localhost').searchParams.get('state');
      stateRequests[state] = (stateRequests[state] || 0) + 1;
      const updated = state === 'closed' && stateRequests[state] > 1;
      return send('application/json', JSON.stringify({state, prs: [pull(updated ? 'Refreshed closed pull request' : `Cached ${state} pull request`)],
        age: 61, refreshing: !updated}));
    }
    if (slowScenario) {
      slowPrRequests++;
      if (slowPrRequests === 1) githubReads++;
      if (slowPrRequests === 2) {
        const snapshot = {state: 'open', prs: [pull('Cached pull request')], age: 65, refreshing: true};
        await new Promise(done => setTimeout(done, 300));
        slowPrReady = true;
        return send('application/json', JSON.stringify(snapshot));
      }
      return send('application/json', JSON.stringify({state: 'open', prs: [pull(slowPrReady ? 'Refreshed pull request' : 'Cached pull request')],
        age: slowPrReady ? 0 : 61, refreshing: !slowPrReady}));
    }
    if (listRequests === 1) {
      githubReads++;
      return send('application/json', JSON.stringify({state: 'open', prs: [pull('Cached pull request')], age: 61, refreshing: true}));
    }
    return send('application/json', JSON.stringify({state: 'open', prs: [pull('Refreshed pull request')], age: 0, refreshing: false}));
  }
  if (pathname === '/api/issues') {
    issueListRequests++;
    slowIssueRequests++;
    if (slowIssueRequests === 1) githubReads++;
    if (slowIssueRequests === 2) {
      const snapshot = {state: 'open', issues: [issue('Cached issue')], age: 95, refreshing: true};
      await new Promise(done => setTimeout(done, 300));
      slowIssueReady = true;
      return send('application/json', JSON.stringify(snapshot));
    }
    return send('application/json', JSON.stringify({state: 'open', issues: [issue(slowIssueReady ? 'Refreshed issue' : 'Cached issue')],
      age: slowIssueReady ? 0 : 91, refreshing: !slowIssueReady}));
  }
  return send('application/json', '{}');
});

await new Promise(resolveListen => server.listen(0, '127.0.0.1', resolveListen));
const profile = await mkdtemp('/tmp/pc737-');
async function browser(budget, outputScreenshot, page = 'prs') {
  const args = [
    '--headless', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--window-size=1440,900', '--force-dark-mode',
    `--user-data-dir=${profile}`, `--virtual-time-budget=${budget}`,
  ];
  if (outputScreenshot) args.push(`--screenshot=${outputScreenshot}`);
  args.push('--dump-dom', `http://127.0.0.1:${server.address().port}/${page}`);
  const child = spawn(process.env.CHROMIUM || 'chromium', args, {
    stdio: ['ignore', 'pipe', 'pipe'], env: {...process.env, HOME: profile, TMPDIR: profile,
      XDG_CONFIG_HOME: profile, XDG_CACHE_HOME: profile, CHROMIUM_USER_FLAGS: ''},
  });
  let output = '';
  let errors = '';
  child.stdout.setEncoding('utf8').on('data', chunk => { output += chunk; });
  child.stderr.setEncoding('utf8').on('data', chunk => { errors += chunk; });
  const code = await new Promise((resolveExit, reject) => {
    child.on('error', reject);
    child.on('exit', resolveExit);
  });
  if (code !== 0) throw new Error(`Chromium exited with ${code}: ${errors.slice(-800)}`);
  return output;
}

try {
  await mkdir(dirname(screenshot), {recursive: true});
  listRequests = 0;
  githubReads = 0;
  const refreshing = await browser(1000, screenshot);
  if (!refreshing.includes('refresh in progress') || !refreshing.includes('Cached pull request')) {
    throw new Error('The stale list age and active refresh status did not render');
  }
  if (listRequests !== 1 || githubReads !== 1) throw new Error(`Expected one cached response and one GitHub read; got ${listRequests} list requests and ${githubReads} GitHub reads`);

  listRequests = 0;
  githubReads = 0;
  const updated = await browser(5000);
  if (!updated.includes('Refreshed pull request')) throw new Error('The one follow-up did not show the refreshed pull request');
  if (listRequests !== 2 || githubReads !== 1) throw new Error(`Expected one follow-up and one GitHub read; got ${listRequests} list requests and ${githubReads} GitHub reads`);

  slowScenario = true;
  listRequests = 0;
  githubReads = 0;
  slowPrRequests = 0;
  slowPrReady = false;
  const slowPr = await browser(8000);
  if (!slowPr.includes('Refreshed pull request')) throw new Error('A slow PR refresh stayed cached after its first follow-up');
  if (listRequests !== 3 || githubReads !== 1) throw new Error(`Expected two follow-ups and one GitHub read for a slow PR refresh; got ${listRequests} list requests and ${githubReads} GitHub reads`);

  issueListRequests = 0;
  githubReads = 0;
  slowIssueRequests = 0;
  slowIssueReady = false;
  const slowIssues = await browser(8000, null, 'issues');
  if (!slowIssues.includes('Refreshed issue')) throw new Error('A slow issue refresh stayed cached after its first follow-up');
  if (issueListRequests !== 3 || githubReads !== 1) throw new Error(`Expected two follow-ups and one GitHub read for a slow issue refresh; got ${issueListRequests} list requests and ${githubReads} GitHub reads`);
  slowScenario = false;

  switchScenario = true;
  stateRequests = {};
  const switched = await browser(10000);
  if (!switched.includes('Refreshed closed pull request')) throw new Error('Switching lists did not show the refreshed closed pull request');
  if (stateRequests.open !== 2 || stateRequests.closed !== 2) {
    throw new Error(`Expected one open follow-up and one closed follow-up; got open=${stateRequests.open || 0}, closed=${stateRequests.closed || 0}`);
  }
  console.log(`PASS: one follow-up shows the refreshed list; screenshot saved: ${screenshot}`);
} finally {
  server.close();
  await rm(profile, {recursive: true, force: true});
}
