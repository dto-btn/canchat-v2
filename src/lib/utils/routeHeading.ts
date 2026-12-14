export function getSectionHeading(
	pathname: string,
	t: (key: string) => string,
	titles: Record<string, () => string>,
	fallback: string
): string {
	const [, , section = '', action] = pathname.split('/');
	const title = Object.hasOwn(titles, section) ? titles[section]() : fallback;
	const prefix = action === 'create' ? t('Create') : action === 'edit' ? t('Edit') : '';
	return prefix ? `${prefix} - ${title}` : title;
}
