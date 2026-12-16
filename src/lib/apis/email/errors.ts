import type { i18n } from 'i18next';

export class SupportEmailError extends Error {
	constructor(public readonly status: number) {
		super(`Support email request failed with status ${status}`);
	}
}

export const getSupportEmailErrorMessage = (error: unknown, i18n: i18n): string | null => {
	if (!(error instanceof SupportEmailError)) return null;

	switch (error.status) {
		case 400:
			return i18n.t(
				'Check your attachments: only PNG, JPEG, GIF, and WebP images are allowed, with a maximum of 3 files.'
			);
		case 413:
			return i18n.t('Your report is too large. Reduce its size and try again.');
		case 429:
			return i18n.t(
				"You've sent too many reports. Please wait up to one hour before trying again."
			);
		case 502:
			return i18n.t('The email service could not confirm submission. Please try again later.');
		case 504:
			return i18n.t(
				'The request timed out. Your report may have been sent; check before trying again.'
			);
		default:
			return null;
	}
};
