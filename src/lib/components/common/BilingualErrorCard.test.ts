import { createInstance, type i18n as i18nType } from 'i18next';
import { afterEach, describe, expect, it, vi } from 'vitest';

import en from '$lib/i18n/locales/en-GB/translation.json';
import fr from '$lib/i18n/locales/fr-CA/translation.json';

import { buildCopy, refreshWithoutCacheTip, tip, type ErrorTip } from './BilingualErrorCard.svelte';

// Same options as initI18n, so empty English values fall back to the key as they do in the app.
const createI18n = async (catalogues: Record<string, Record<string, string>>) => {
	const i18n = createInstance();
	await i18n.init({
		lng: 'en-GB',
		fallbackLng: 'en-GB',
		returnEmptyString: false,
		interpolation: { escapeValue: false },
		resources: Object.fromEntries(
			Object.entries(catalogues).map(([locale, translation]) => [locale, { translation }])
		)
	});
	return i18n;
};

const keySegments = (segments: ErrorTip) =>
	segments.flatMap((segment) => (segment.type === 'keys' ? [segment.keys] : []));

afterEach(() => {
	vi.restoreAllMocks();
});

describe('tip', () => {
	it('keeps a sentence without placeholders as one text segment', () => {
		expect(tip('Check the web address for typos.')).toEqual([
			{ type: 'text', text: 'Check the web address for typos.' }
		]);
	});

	it('puts each shortcut where its placeholder is', () => {
		expect(tip('Press {{save}} to save.', { save: ['Ctrl', 'S'] })).toEqual([
			{ type: 'text', text: 'Press ' },
			{ type: 'keys', keys: ['Ctrl', 'S'] },
			{ type: 'text', text: ' to save.' }
		]);
	});

	it('accepts spaces inside the braces, as i18next does', () => {
		expect(tip('Press {{ save }}', { save: ['Ctrl', 'S'] })).toEqual([
			{ type: 'text', text: 'Press ' },
			{ type: 'keys', keys: ['Ctrl', 'S'] }
		]);
	});

	it('drops a placeholder with no shortcut and warns', () => {
		const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});

		expect(tip('Press {{renamed}} now.', { save: ['Ctrl', 'S'] })).toEqual([
			{ type: 'text', text: 'Press ' },
			{ type: 'text', text: ' now.' }
		]);
		expect(warn).toHaveBeenCalledWith(expect.stringContaining('{{renamed}}'));
	});
});

describe('refreshWithoutCacheTip', () => {
	it.each([
		['en-GB', 'Shift', 'Command'],
		['fr-CA', 'Maj', 'Commande']
	])('shows both shortcuts in %s', async (locale, shift, command) => {
		const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
		const i18n = await createI18n({ 'en-GB': en, 'fr-CA': fr });

		const segments = refreshWithoutCacheTip(i18n.getFixedT(locale));

		expect(keySegments(segments)).toEqual([
			['Ctrl', shift, 'R'],
			[{ glyph: '⌘', label: command }, shift, 'R']
		]);
		expect(segments.some((segment) => segment.type === 'text' && segment.text.includes('{{'))).toBe(
			false
		);
		// A warning here means the catalogue renamed a placeholder.
		expect(warn).not.toHaveBeenCalled();
	});
});

describe('buildCopy', () => {
	const build = (i18n: i18nType) =>
		buildCopy(i18n, (t) => ({
			heading: t('Service unavailable'),
			supportHeading: t('CANChat Support'),
			title: t('CANChat isn’t available right now'),
			message: t('We couldn’t connect to CANChat. Check your internet connection, then try again.'),
			tipsSummary: t('Still seeing this message?'),
			tips: [refreshWithoutCacheTip(t)],
			supportMessage: t('Still seeing this message?')
		}));

	it('translates each column with its own locale, whatever the current language', async () => {
		const i18n = await createI18n({ 'en-GB': en, 'fr-CA': fr });
		await i18n.changeLanguage('fr-CA');

		expect(build(i18n).map(({ lang, heading }) => [lang, heading])).toEqual([
			['en', 'Service unavailable'],
			['fr', 'Service non disponible']
		]);
	});

	it('leaves out the French column until its catalogue loads', async () => {
		const i18n = await createI18n({ 'en-GB': en });

		expect(build(i18n).map(({ lang }) => lang)).toEqual(['en']);
	});
});
