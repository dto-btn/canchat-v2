import { describe, expect, it } from 'vitest';
import { normalizeResponseLanguage } from './response-language';

describe('normalizeResponseLanguage', () => {
	it('accepts supported languages', () => {
		expect(normalizeResponseLanguage('en')).toBe('en');
		expect(normalizeResponseLanguage('fr')).toBe('fr');
	});

	it('rejects malformed or unsupported saved values', () => {
		for (const value of ['', 'en-GB', 'FR', null, undefined, {}, 1]) {
			expect(normalizeResponseLanguage(value)).toBeUndefined();
		}
	});
});
