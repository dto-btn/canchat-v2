import { WEBUI_API_BASE_URL } from '$lib/constants';
import { SupportEmailError } from '$lib/apis/email/errors';
import type { SupportEmailResponse } from '$lib/apis/email';

type SuggestionItem = {
	description: string;
	files?: null | FileList;
};

export const createSuggestion = async (
	token: string,
	suggestion: SuggestionItem
): Promise<SupportEmailResponse> => {
	const formData = new FormData();

	formData.append('description', suggestion.description);

	if (suggestion.files) {
		Array.from(suggestion.files).forEach((file) => {
			formData.append('files', file);
		});
	}

	const res = await fetch(`${WEBUI_API_BASE_URL}/email/suggestion`, {
		method: 'POST',
		headers: {
			Accept: 'application/json',
			authorization: `Bearer ${token}`
		},
		body: formData
	});
	if (!res.ok) {
		throw new SupportEmailError(res.status);
	}
	return res.json();
};
