import { expect, test, type Page } from '@playwright/test';

type Locale = 'en-GB' | 'fr-CA';

async function mockBackend(
	page: Page,
	role: 'admin' | 'user' = 'admin',
	locale: Locale | null = 'en-GB',
	defaultLocale: Locale = 'en-GB'
) {
	const terms = { accepted: true, statusCode: 200, statusRequests: 0 };
	if (locale) {
		await page.addInitScript((initialLocale) => {
			if (!sessionStorage.getItem('test-locale-initialized')) {
				localStorage.setItem('locale', initialLocale);
				sessionStorage.setItem('test-locale-initialized', 'true');
			}
		}, locale);
	}
	await page.route('**/ws/**', (route) => route.abort());
	await page.route('**/api/**', async (route) => {
		const request = route.request();
		const path = new URL(request.url()).pathname;
		const origin = request.headers().origin;
		const headers = origin
			? {
					'access-control-allow-origin': origin,
					'access-control-allow-credentials': 'true',
					'access-control-allow-headers': '*',
					'access-control-allow-methods': 'GET, POST, PUT, DELETE, OPTIONS'
				}
			: {};
		if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers });

		let json: unknown = [];
		if (path === '/api/config') {
			json = { name: 'Test', default_locale: defaultLocale, features: { enable_websocket: false } };
		} else if (path === '/api/v1/auths/' || path === '/api/v1/auths/refresh') {
			json = {
				id: 'test',
				name: 'Test',
				email: 'test@example.invalid',
				role,
				token: 'test',
				expires_at: 4102444800,
				permissions: { workspace: {} }
			};
		} else if (path.startsWith('/api/v1/terms/status')) {
			terms.statusRequests++;
			if (terms.statusCode !== 200) {
				return route.fulfill({
					status: terms.statusCode,
					json: { detail: 'Unavailable' },
					headers
				});
			}
			json = terms.accepted ? { accepted_at: 1 } : null;
		} else if (path === '/api/v1/terms/accept' && request.method() === 'POST') {
			terms.accepted = true;
			json = { accepted_at: 1 };
		} else if (path === '/api/models') {
			json = { data: [] };
		} else if (path.includes('/users/user/settings')) {
			json = { ui: {} };
		} else if (path.includes('/config')) {
			json = {};
		}
		await route.fulfill({ status: 200, json, headers });
	});
	return terms;
}

for (const [path, expected, defaultLocale] of [
	['/fr', 'fr-CA', 'en-GB'],
	['/en', 'en-GB', 'fr-CA'],
	['/', 'fr-CA', 'fr-CA']
] as const) {
	test(`first visit to ${path} uses ${expected} with server default ${defaultLocale}`, async ({
		page
	}) => {
		await mockBackend(page, 'admin', null, defaultLocale);
		await page.goto(path);
		await expect(
			page.getByRole('button', { name: expected === 'en-GB' ? 'Français' : 'English', exact: true })
		).toBeVisible();
		await expect(page.locator('html')).toHaveAttribute('lang', expected);
		expect(await page.evaluate(() => localStorage.getItem('locale'))).toBe(expected);
	});
}

test('opens and switches localized terms pages', async ({ page }) => {
	await mockBackend(page, 'admin', 'fr-CA');
	await page.goto('/en/terms');
	await expect(page.getByRole('heading', { name: 'CANChat – Terms of Use' })).toBeVisible();
	await expect(page.locator('html')).toHaveAttribute('lang', 'en-GB');
	const french = page.getByRole('link', { name: 'Français', exact: true });
	await expect(french).toHaveAttribute('lang', 'fr-CA');
	await expect(french).toHaveAttribute('hreflang', 'fr-CA');
	await french.click();
	await expect(page).toHaveURL(/\/fr\/conditions$/);
	await expect(page.locator('html')).toHaveAttribute('lang', 'fr-CA');
	const english = page.getByRole('link', { name: 'English', exact: true });
	await expect(english).toHaveAttribute('lang', 'en-GB');
	await expect(english).toHaveAttribute('hreflang', 'en-GB');
	await english.click();
	await expect(page).toHaveURL(/\/en\/terms$/);
	await expect(page.locator('html')).toHaveAttribute('lang', 'en-GB');

	await page.goto('/fr/conditions');
	await expect(page.locator('html')).toHaveAttribute('lang', 'fr-CA');
	await expect(page.getByRole('link', { name: 'English', exact: true })).toBeVisible();
});

for (const [alias, target, returnLabel] of [
	['/terms', '/en/terms', 'Return to CANChat'],
	['/conditions', '/fr/conditions', 'Retour à CANChat']
] as const) {
	test(`legacy ${alias} retains search and fragment on entry and client navigation`, async ({
		page
	}) => {
		await mockBackend(page);
		await page.goto(`${alias}?from=direct#one`);
		await expect(page).toHaveURL(
			(url) => url.pathname + url.search + url.hash === `${target}?from=direct#one`
		);
		await expect(page.getByRole('button', { name: returnLabel })).toBeEnabled();
		// Follow an old link without reloading the document, as in a bookmarked chat message.
		await page.evaluate((href) => {
			const link = document.createElement('a');
			link.href = href;
			link.textContent = 'Legacy link';
			document.body.append(link);
		}, `${alias}?from=chat#two`);
		await page.getByRole('link', { name: 'Legacy link' }).click();
		await expect(page).toHaveURL(
			(url) => url.pathname + url.search + url.hash === `${target}?from=chat#two`
		);
	});
}

test('French terms retries an unavailable status and offers support rather than acceptance', async ({
	page
}) => {
	const terms = await mockBackend(page);
	terms.statusCode = 503;
	await page.goto('/fr/conditions');
	await expect(
		page.getByRole('alert').getByRole('link', { name: "l'assistance CANChat" })
	).toBeVisible();
	expect(terms.statusRequests).toBe(3);
	await expect(page.getByRole('button', { name: "J'accepte les conditions" })).toHaveCount(0);
});

test('English terms can be accepted and return the user to CANChat', async ({ page }) => {
	const terms = await mockBackend(page);
	terms.accepted = false;
	await page.goto('/en/terms');
	await page.getByRole('button', { name: 'I Accept Terms' }).click();
	await expect(page).toHaveURL((url) => url.pathname === '/');
	expect(terms.accepted).toBe(true);
});

test('switches workspace URLs without losing unsaved input or URL state', async ({ page }) => {
	await mockBackend(page);
	await page.goto('/fr/espace-travail/invites/creer?x=1#test');
	const title = page.locator('form input').first();
	await expect(title).toBeVisible();
	await expect(page.locator('html')).toHaveAttribute('lang', 'fr-CA');
	await title.fill('Unsaved text');

	const english = page.getByRole('button', { name: 'English', exact: true });
	await expect(english).toHaveAttribute('lang', 'en-GB');
	await english.click();
	await expect(page).toHaveURL(/\/en\/workspace\/prompts\/create\?x=1#test$/);
	await expect(page.locator('html')).toHaveAttribute('lang', 'en-GB');
	await expect(title).toHaveValue('Unsaved text');

	const french = page.getByRole('button', { name: 'Français', exact: true });
	await expect(french).toHaveAttribute('lang', 'fr-CA');
	await french.click();
	await expect(page).toHaveURL(/\/fr\/espace-travail\/invites\/creer\?x=1#test$/);
	await expect(title).toHaveValue('Unsaved text');
	await page.goBack();
	await expect(page).toHaveURL(/\/en\/workspace\/prompts\/create\?x=1#test$/);
	await expect(page.locator('html')).toHaveAttribute('lang', 'en-GB');
	await expect(title).toHaveValue('Unsaved text');
	await page.goForward();
	await expect(page).toHaveURL(/\/fr\/espace-travail\/invites\/creer\?x=1#test$/);
	await expect(page.locator('html')).toHaveAttribute('lang', 'fr-CA');
	await page.reload();
	await expect(title).toBeVisible();
	await expect(page.locator('html')).toHaveAttribute('lang', 'fr-CA');
});

test('localizes admin links and keeps legacy URLs working', async ({ page }) => {
	await mockBackend(page);
	await page.goto('/en/admin/functions');
	await expect(page.getByRole('link', { name: 'Create a function' })).toHaveAttribute(
		'href',
		'/en/admin/functions/create'
	);
	await page.getByRole('button', { name: 'Français', exact: true }).click();
	await expect(page).toHaveURL(/\/fr\/admin\/fonctions$/);
	const current = page.locator('nav a[aria-current]');
	await expect(current).toHaveCount(1);
	await expect(current).toHaveAttribute('aria-current', 'page');
	await expect(current).toHaveCSS('text-decoration-line', 'underline');
	const create = page.getByRole('link', { name: 'Créer une fonction' });
	await expect(create.locator('svg')).toHaveAttribute('aria-hidden', 'true');
	await create.click();
	await expect(page).toHaveURL(/\/fr\/admin\/fonctions\/creer$/);
	await expect(current).toHaveAttribute('aria-current', 'location');

	await page.goto('/admin/functions');
	await expect(page.locator('a[href="/fr/admin/fonctions/creer"]')).toBeVisible();
});

for (const [path, name] of [
	['/en/workspace/models', 'Create a model'],
	['/fr/espace-travail/modeles', 'Créer un modèle'],
	['/en/workspace/tools', 'Create a tool'],
	['/fr/espace-travail/outils', 'Créer un outil']
]) {
	test(`names the create action and marks the active link on ${path}`, async ({ page }) => {
		await mockBackend(page);
		await page.goto(path);
		const current = page.locator('nav a[aria-current]');
		await expect(current).toHaveCount(1);
		await expect(current).toHaveAttribute('href', path);
		await expect(current).toHaveAttribute('aria-current', 'page');
		await expect(current).toHaveCSS('text-decoration-line', 'underline');
		const create = page.getByRole('link', { name, exact: true });
		await expect(create).toBeVisible();
		await expect(create.locator('svg')).toHaveAttribute('aria-hidden', 'true');
	});
}

test('enforces workspace permissions on translated paths', async ({ page }) => {
	await mockBackend(page, 'user');
	await page.goto('/fr/espace-travail/modeles');
	await expect(page).toHaveURL(/\/$/, { timeout: 30000 });
});
