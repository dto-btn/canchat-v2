export const EMPTY_RESPONSE_ERROR = 'empty_response';

type ChatError = { type?: string; content?: unknown } | boolean | null | undefined;

/** Reads the message from a string, Error, {message}, {detail} or nested provider error. */
export const getChatErrorMessage = (error: unknown): string => {
	if (error && typeof error === 'object') {
		const { detail, error: nested, message } = error as Record<string, unknown>;
		const value = detail || nested || message;
		return value ? getChatErrorMessage(value) : JSON.stringify(error);
	}
	return String(error ?? '');
};

export const isEmptyResponseError = (error: unknown): boolean =>
	typeof error === 'object' && (error as { type?: string } | null)?.type === EMPTY_RESPONSE_ERROR;

/** Empty answers are saved untranslated so they follow the interface language when displayed. */
export const buildResponseError = (
	error: unknown,
	translate: (key: string) => string,
	heading: string
): { type?: string; content: string } => {
	const message = getChatErrorMessage(error);
	return isEmptyResponseError(error)
		? { type: EMPTY_RESPONSE_ERROR, content: message }
		: { content: `${heading}\n${translate(message)}` };
};

/** An empty answer is not a failure, so it should not stop the user from sending another message. */
export const blocksNextPrompt = (error: ChatError): boolean =>
	Boolean(error) && !isEmptyResponseError(error);
