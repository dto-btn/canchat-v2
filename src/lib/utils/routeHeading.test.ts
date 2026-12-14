import { describe, expect, it } from 'vitest';
import { getSectionHeading } from './routeHeading';

describe('getSectionHeading', () => {
	const translations: Record<string, string> = { Create: 'Créer', Edit: 'Modifier' };
	const t = (key: string) => translations[key] ?? key;
	const titles = { models: () => 'Modèles' };

	it('resolves sections and translates create/edit prefixes', () => {
		expect(getSectionHeading('/workspace/models', t, titles, 'Espace')).toBe('Modèles');
		expect(getSectionHeading('/workspace/models/create', t, titles, 'Espace')).toBe(
			'Créer - Modèles'
		);
		expect(getSectionHeading('/workspace/models/edit/id', t, titles, 'Espace')).toBe(
			'Modifier - Modèles'
		);
		expect(getSectionHeading('/workspace/models/id', t, titles, 'Espace')).toBe('Modèles');
	});

	it('uses the fallback for roots and unknown sections', () => {
		for (const path of ['/workspace', '/workspace/', '/workspace/unknown', '/workspace/toString']) {
			expect(getSectionHeading(path, t, titles, 'Espace')).toBe('Espace');
		}
		expect(getSectionHeading('/workspace/unknown/create', t, titles, 'Espace')).toBe(
			'Créer - Espace'
		);
	});
});
