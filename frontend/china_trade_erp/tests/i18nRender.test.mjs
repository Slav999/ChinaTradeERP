import assert from 'node:assert/strict';
import test from 'node:test';
import { createSSRApp } from 'vue';
import { renderToString } from '@vue/server-renderer';

globalThis.localStorage = { getItem: key => key === 'current_user_profile' ? JSON.stringify({notification_language:'ru'}) : 'en' };
const { t, languageState } = await import('../src/i18n.js');

test('profile language is selected before the first render, ahead of stale local preference', async () => {
  assert.equal(languageState.locale,'ru');
  const app = createSSRApp({ template:'<h1>{{ $t("Supplier Orders") }}</h1>' });
  app.config.globalProperties.$t=t;
  const html = await renderToString(app);
  assert.match(html,/Заказы поставщикам/);
  assert.doesNotMatch(html,/Supplier Orders/);
});

test('the same translation function renders English without a DOM translation pass', async () => {
  languageState.locale='en';
  const app = createSSRApp({ template:'<h1>{{ $t("Customer Orders") }}</h1>' });
  app.config.globalProperties.$t=t;
  assert.match(await renderToString(app),/Customer Orders/);
  languageState.locale='ru';
});
