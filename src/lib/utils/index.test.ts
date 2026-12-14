import { describe, it, expect } from 'vitest';
import { getMessageHeadingPreview, processResponseContent } from './index';

describe('getMessageHeadingPreview', () => {
	it('uses the visible answer rather than collapsed reasoning and Markdown markers', () => {
		const content =
			'<details type="reasoning" done="true">\n<summary>Thought process</summary>\n> private reasoning\n</details>\n## Answer\n**Hello** [world](https://example.com)';
		expect(getMessageHeadingPreview(content)).toBe('Answer Hello world');
	});

	it('preserves hyphens and underscores in ordinary text', () => {
		expect(getMessageHeadingPreview("Qu'est-ce que c'est?")).toBe("Qu'est-ce que c'est?");
		expect(getMessageHeadingPreview('COVID-19 2026-12-01 snake_case_name')).toBe(
			'COVID-19 2026-12-01 snake_case_name'
		);
	});

	it('does not expose incomplete reasoning while streaming', () => {
		expect(getMessageHeadingPreview('<details type="reasoning" done="false">\nsecret')).toBe('');
	});

	it.each(['tool_calls', 'code_interpreter'])('excludes %s details from previews', (type) => {
		expect(
			getMessageHeadingPreview(
				`Before<details type="${type}" done="true"><summary>Tool Executed</summary>hidden</details>Result`
			)
		).toBe('Before Result');
		expect(getMessageHeadingPreview(`Answer<details type="${type}" done="false">hidden`)).toBe(
			'Answer'
		);
	});

	it('excludes open and untyped details and separates remaining HTML text', () => {
		expect(
			getMessageHeadingPreview(
				'<details open><summary>Extra</summary>hidden</details><p>Hello</p><p>world</p>'
			)
		).toBe('Hello world');
	});

	it('limits the preview to 100 characters', () => {
		expect(getMessageHeadingPreview('a'.repeat(120))).toHaveLength(100);
		expect(getMessageHeadingPreview('a'.repeat(99) + '😀b')).toBe('a'.repeat(99) + '😀');
		expect(getMessageHeadingPreview('😀'.repeat(101))).toBe('😀'.repeat(100));
	});

	it('skips long or incomplete code blocks before building the preview', () => {
		expect(getMessageHeadingPreview('```python\n' + 'x'.repeat(1500) + '\n```\n**Answer**')).toBe(
			'Answer'
		);
		expect(getMessageHeadingPreview('Before\n```python\nunfinished')).toBe('Before');
	});

	it('does not split an emoji at the input boundary', () => {
		expect(getMessageHeadingPreview('<p>' + ' '.repeat(996) + '😀')).toBe('😀');
	});
});

describe('processResponseContent — undelimited TeX wrapping', () => {
	// The exact failing case from the user report
	it('wraps \\boxed{...} in $ delimiters', () => {
		const input = '**Final Answer:**\n\\boxed{4\\ \\text{gallons}}';
		const output = processResponseContent(input);
		expect(output).toContain('$\\boxed{4\\ \\text{gallons}}$');
		// The surrounding markdown should be untouched
		expect(output).toContain('**Final Answer:**');
	});

	it('wraps \\frac{...}{...} in $ delimiters', () => {
		const input = 'The answer is \\frac{1}{2} of the total.';
		const output = processResponseContent(input);
		expect(output).toContain('$\\frac{1}{2}$');
	});

	it('wraps \\sqrt{...} in $ delimiters', () => {
		const input = 'The hypotenuse is \\sqrt{a^2 + b^2}.';
		const output = processResponseContent(input);
		expect(output).toContain('$\\sqrt{a^2 + b^2}$');
	});

	it('does not double-wrap already-delimited inline math', () => {
		const input = 'Already wrapped: $\\boxed{x}$';
		const output = processResponseContent(input);
		// Should not become $$\boxed{x}$$ or $$$\boxed{x}$$$
		expect(output).toBe('Already wrapped: $\\boxed{x}$');
	});

	it('does not double-wrap already-delimited block math', () => {
		const input = '$$\n\\boxed{x}\n$$';
		const output = processResponseContent(input);
		expect(output).toBe('$$\n\\boxed{x}\n$$');
	});

	it('does not touch TeX inside a code block', () => {
		const input = '```\n\\boxed{not math}\n```';
		const output = processResponseContent(input);
		expect(output).toBe('```\n\\boxed{not math}\n```');
	});

	it('does not touch TeX inside inline code', () => {
		const input = 'Use the `\\boxed{x}` command in LaTeX.';
		const output = processResponseContent(input);
		expect(output).toBe('Use the `\\boxed{x}` command in LaTeX.');
	});

	it('handles nested braces in \\boxed', () => {
		const input = '\\boxed{\\frac{1}{2}}';
		const output = processResponseContent(input);
		expect(output).toContain('$\\boxed{\\frac{1}{2}}$');
	});

	it('trims leading/trailing whitespace', () => {
		expect(processResponseContent('  hello  ')).toBe('hello');
	});
});
