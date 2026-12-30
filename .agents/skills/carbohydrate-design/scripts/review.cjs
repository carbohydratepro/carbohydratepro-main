// リポジトリ直下から実行。空のブラウザーでローカルの公開・デモ画面だけを読む。
const { chromium } = require(require.resolve('playwright', { paths: [process.cwd()] }));
const origin = 'http://127.0.0.1:8000';
const routes = ['top', 'login', 'signup', ...[
  'home', 'expenses', 'budget', 'tasks', 'board', 'habits', 'memos', 'shopping', 'cooking', 'workspace',
].map(name => 'demo/' + name)];
const widths = [320, 390, 430, 600, 767, 768, 840, 992, 1024, 1440];

async function checkLayout() {
  await document.fonts.ready;
  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const errors = [];
  const compact = [];
  if (document.documentElement.scrollWidth > innerWidth + 1) errors.push('document');
  for (const el of document.querySelectorAll('button,a[href],input,select,textarea,summary,[role=button]')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || !el.checkVisibility() || el.closest('[inert],[hidden],.skip-link')) continue;
    const label = el.localName + '.' + [...el.classList].slice(0, 3).join('.');
    if (r.left < -1 || r.right > innerWidth + 1) {
      // スクロールできる局所領域だけを除外。bodyのoverflow:hiddenは見切れを隠せるので除外しない。
      let node = el.parentElement;
      while (node && node !== document.body && !(['auto', 'scroll'].includes(getComputedStyle(node).overflowX)
          && node.scrollWidth > node.clientWidth)) node = node.parentElement;
      if (!node || node === document.body) errors.push(label);
    }
    if (window.matchMedia('(pointer: coarse)').matches && Math.min(r.width, r.height) < 43.5
        && el.matches('.btn, .bottomnav-item, .shopping-check-btn, .navbar-toggler, .memo-toolbar-settings, .kanban-add-btn')) {
      compact.push([label, Math.round(r.width), Math.round(r.height)].join(' '));
    }
  }
  return { errors, compact };
}

async function review() {
  const browser = await chromium.launch();
  const hints = new Set();
  let views = 0;
  let issues = 0;
  try {
    for (const touch of [true, false]) {
      const page = await browser.newPage({ hasTouch: touch, locale: 'ja-JP', timezoneId: 'Asia/Tokyo',
        reducedMotion: 'reduce', serviceWorkers: 'block' });
      await page.route('**/*', route => {
        const req = route.request();
        return req.method() === 'GET' && new URL(req.url()).origin === origin ? route.continue() : route.abort();
      });
      for (const name of routes) {
        const url = origin + '/' + name + '/';
        for (const width of widths.filter(w => touch === (w <= 840))) {
          await page.setViewportSize({ width, height: width < 600 ? 740 : 900 });
          const response = await page.goto(url, { waitUntil: 'load' });
          if (response?.status() !== 200 || page.url() !== url) throw new Error('Unexpected route: ' + name);
          const result = await page.evaluate(checkLayout);
          views++;
          if (result.errors.length) {
            console.error(name, width, [...new Set(result.errors)]);
            issues++;
          }
          for (const item of result.compact) hints.add(name + ' ' + item);
        }
      }
      await page.close();
    }
  } finally {
    await browser.close();
  }
  console.log('Layouts:', views, 'overflow candidates:', issues);
  console.log('Touch targets to review (not automatic failures):', hints.size);
  for (const item of hints) console.log(item);
  if (issues) process.exitCode = 1;
}
review().catch(error => { console.error(error.message); process.exitCode = 1; });
