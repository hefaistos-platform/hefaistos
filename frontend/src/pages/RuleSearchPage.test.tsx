import React from 'react';
import { render } from '@testing-library/react';
import { highlightRuleText, safeHighlightColor } from './RuleSearchPage';

jest.mock('@apollo/client', () => ({ gql: jest.fn() }));
jest.mock('@apollo/client/react', () => ({ useLazyQuery: jest.fn(), useMutation: jest.fn() }));
jest.mock('react-router-dom', () => ({}));

test('untrusted rule text is text rather than markup, with or without a search term', () => {
  const title = '<img src=x onerror=alert(1)>';
  const { container, rerender } = render(<>{highlightRuleText(title, '', true, 'yellow')}</>);
  expect(container.textContent).toBe(title);
  expect(container.querySelector('img')).toBeNull();
  rerender(<>{highlightRuleText(title, 'img', true, 'yellow')}</>);
  expect(container.textContent).toBe(title);
  expect(container.querySelector('img')).toBeNull();
  expect(container.querySelector('mark')?.textContent).toBe('img');
});

test('URL highlight colors are restricted; none disables highlighting', () => {
  expect(safeHighlightColor('"><img src=x>')).toBe('yellow');
  expect(safeHighlightColor('#e0f2ff')).toBe('#e0f2ff');
  expect(highlightRuleText('Literal a+b', 'a+b', false, 'none')).toBe('Literal a+b');
  const { container } = render(<>{highlightRuleText('Literal a+b', 'a+b', false, 'yellow')}</>);
  expect(container.querySelector('mark')?.textContent).toBe('a+b');
});
