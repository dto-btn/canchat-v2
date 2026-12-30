import { describe, expect, it } from 'vitest';
import { blocksNextPrompt, buildResponseError, getChatErrorMessage } from './chat-errors';

const EMPTY = 'No answer was returned. Try enabling Web Search.';
const translate = (key: string) => `fr:${key}`;

describe('chat errors', () => {
	it.each([
		['boom'],
		[new Error('boom')],
		[{ message: 'boom' }],
		[{ detail: 'boom' }],
		[{ error: 'boom' }],
		[{ error: { message: 'boom' } }]
	])('reads the message from %o', (error) => {
		expect(getChatErrorMessage(error)).toBe('boom');
	});

	it('keeps unrecognised provider errors readable', () => {
		expect(getChatErrorMessage({ code: 503 })).toBe('{"code":503}');
	});

	it('shows an empty answer without the heading and saves it untranslated', () => {
		const error = buildResponseError(
			{ type: 'empty_response', message: EMPTY },
			translate,
			'Heading'
		);
		expect(error).toEqual({ type: 'empty_response', content: EMPTY });
		expect(blocksNextPrompt(error)).toBe(false);
	});

	it('shows other errors under the heading and blocks the next prompt', () => {
		const error = buildResponseError('boom', translate, 'Heading');
		expect(error).toEqual({ content: 'Heading\nfr:boom' });
		expect(blocksNextPrompt(error)).toBe(true);
	});

	it.each([
		[true, true],
		[null, false],
		[undefined, false]
	])('handles a stored error of %s', (error, blocked) => {
		expect(blocksNextPrompt(error)).toBe(blocked);
	});
});
