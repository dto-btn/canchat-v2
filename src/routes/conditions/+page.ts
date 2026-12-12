import { redirect } from '@sveltejs/kit';
import { OLA_FRENCH_TERMS_PATH } from '$lib/constants';
import type { PageLoad } from './$types';

export const load: PageLoad = ({ url }) => {
	const destination = new URL(url.href);
	destination.pathname = OLA_FRENCH_TERMS_PATH;
	redirect(308, destination);
};
