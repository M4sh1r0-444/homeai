import globals from 'globals';
import hooks from 'eslint-plugin-react-hooks';

export default [{ignores: ['dist/**', 'node_modules/**', 'test-results/**', 'playwright-report/**']}, {
  files: ['**/*.{js,jsx,mjs}'],
  languageOptions: {ecmaVersion: 'latest', sourceType: 'module', globals: {...globals.browser, ...globals.node}, parserOptions: {ecmaFeatures: {jsx: true}}},
  plugins: {'react-hooks': hooks},
  rules: {'no-undef': 'error', 'no-unreachable': 'error', 'react-hooks/rules-of-hooks': 'error', 'react-hooks/exhaustive-deps': 'error'},
}];
