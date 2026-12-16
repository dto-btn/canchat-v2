import { WEBUI_API_BASE_URL } from '$lib/constants';
import { SupportEmailError } from '$lib/apis/email/errors';
import type { SupportEmailResponse } from '$lib/apis/email';

type IssueItem = {
	description: string;
	stepsToReproduce: string;
	files?: null | FileList;
};

export const createIssue = async (
	token: string,
	issue: IssueItem
): Promise<SupportEmailResponse> => {
	const formData = new FormData();

	formData.append('description', issue.description);
	formData.append('stepsToReproduce', issue.stepsToReproduce);

	if (issue.files) {
		Array.from(issue.files).forEach((file) => {
			formData.append('files', file);
		});
	}

	const res = await fetch(`${WEBUI_API_BASE_URL}/email/issue`, {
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
