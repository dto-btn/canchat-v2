export const RESPONSE_LANGUAGES = [
	{ code: 'en', label: 'English' },
	{ code: 'fr', label: 'Français' }
] as const;

export type ResponseLanguage = (typeof RESPONSE_LANGUAGES)[number]['code'];

export const normalizeResponseLanguage = (value: unknown): ResponseLanguage | undefined =>
	RESPONSE_LANGUAGES.find((language) => language.code === value)?.code;
