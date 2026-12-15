import { test, expect } from '../../../src/fixtures/base-fixture';

// Both error pages show English and French side by side whatever the locale,
// so the same assertions run in the EN and FR projects.

test.describe('Service unavailable page', () => {
	test('shows a retry message while the backend is down, then recovers', async ({ userPage }) => {
		const { page } = userPage;
		const english = page.locator('section[lang="en"]');
		const french = page.locator('section[lang="fr"]');

		await page.route('**/api/config', (route) => route.abort());
		await page.goto('/');
		await expect(page).toHaveURL(/\/error$/);

		await expect(english.getByRole('heading', { level: 2 })).toHaveText(
			'CANChat isn’t available right now'
		);
		await expect(french.getByRole('heading', { level: 2 })).toHaveText(
			'CANChat n’est pas accessible pour le moment'
		);

		await english.getByRole('button', { name: 'Check again' }).click();
		await expect(english.getByRole('status')).toHaveText(/still can’t connect/);
		await expect(french.getByRole('status')).toHaveText(/toujours impossible/);

		await page.unroute('**/api/config');
		const configOk = page.waitForResponse((res) => res.url().endsWith('/api/config') && res.ok());
		await english.getByRole('button', { name: 'Check again' }).click();
		await configOk;
		await expect(page).toHaveURL(/\/(\?.*)?$/);
	});
});

test.describe('Error boundary page', () => {
	test('shows a bilingual 404 with a link to the home page', async ({ userPage }) => {
		const { page } = userPage;

		await page.goto('/does-not-exist');

		await expect(page.getByRole('heading', { level: 1 })).toHaveText('Error 404 / Erreur 404');
		await expect(page.getByRole('link', { name: 'Go to the home page' })).toHaveAttribute(
			'href',
			'/'
		);
		await expect(page.getByRole('link', { name: 'Aller à la page d’accueil' })).toHaveAttribute(
			'href',
			'/'
		);
		await expect(page.getByRole('button', { name: 'Refresh page' })).toHaveCount(0);
	});
});
