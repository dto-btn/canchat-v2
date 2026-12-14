import { get } from 'svelte/store';
import { afterEach, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import i18n from '$lib/i18n';
import { switchLanguage } from './navigation';

vi.mock('$app/navigation', () => ({ goto: vi.fn() }));
afterEach(() => {
	vi.restoreAllMocks();
	vi.clearAllMocks();
});

it('keeps the language unchanged when navigation returns without committing', async () => {
	const changeLanguage = vi.spyOn(get(i18n), 'changeLanguage').mockResolvedValue(get(i18n).t);
	vi.mocked(goto).mockResolvedValue(undefined);
	await switchLanguage(new URL('https://example.test/en/workspace/tools?q=1#item'), 'fr-CA');
	expect(goto).toHaveBeenCalledWith('/fr/espace-travail/outils?q=1#item', {
		keepFocus: true,
		noScroll: true
	});
	expect(changeLanguage).not.toHaveBeenCalled();
});

it('changes language directly on a page without a localized URL', async () => {
	const changeLanguage = vi.spyOn(get(i18n), 'changeLanguage').mockResolvedValue(get(i18n).t);
	await switchLanguage(new URL('https://example.test/'), 'fr-CA');
	expect(goto).not.toHaveBeenCalled();
	expect(changeLanguage).toHaveBeenCalledWith('fr-CA');
});
