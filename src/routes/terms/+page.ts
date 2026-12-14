import { redirect } from '@sveltejs/kit';
import { OLA_ENGLISH_TERMS_PATH } from '$lib/constants';
import type { PageLoad } from './$types';

export const load: PageLoad = ({ url }) => {
	const destination = new URL(url.href);
	destination.pathname = OLA_ENGLISH_TERMS_PATH;
	redirect(308, destination);
};
