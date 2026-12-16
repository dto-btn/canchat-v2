import type { Reroute } from '@sveltejs/kit';
import { reroutedPath } from '$lib/utils/localizedRoutes';

export const reroute: Reroute = ({ url }) => reroutedPath(url.pathname);
