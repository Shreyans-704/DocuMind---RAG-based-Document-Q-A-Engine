#!/usr/bin/env python3
"""Fix markdown linting errors in README.md"""

import re

# Read the README
with open('README.md', 'r', encoding='utf-8') as f:
    content = f.read()

print('Fixing markdown linting errors...')

# Fix 1: Ensure code blocks have language specifiers and blank lines
lines = content.split('\n')
fixed_lines = []
i = 0
while i < len(lines):
    line = lines[i]
    
    # If it's a code fence without language spec
    if line.strip().startswith('```') and line.strip() == '```':
        # Check previous line
        if fixed_lines and fixed_lines[-1].strip() != '':
            fixed_lines.append('')  # Add blank line before code block
        fixed_lines.append(line)
        
        # Try to detect language from context
        if i + 1 < len(lines):
            next_line = lines[i + 1]
            if 'bash' in next_line or 'curl' in next_line or 'python -m' in next_line:
                # Remove the ``` and add language
                fixed_lines[-1] = '```bash'
            elif next_line.strip().startswith('{') or 'json' in next_line:
                fixed_lines[-1] = '```json'
            elif next_line.strip().startswith('[') or 'response' in next_line:
                fixed_lines[-1] = '```json'
            elif 'import ' in next_line or 'def ' in next_line or next_line.strip().startswith('#'):
                fixed_lines[-1] = '```python'
            elif 'GET ' in next_line or 'POST ' in next_line:
                fixed_lines[-1] = '```'
    elif line.strip().startswith('```') and line.strip() != '```':
        # Already has language spec or content
        if fixed_lines and fixed_lines[-1].strip() != '':
            fixed_lines.append('')
        fixed_lines.append(line)
    elif line.strip() == '```' and i > 0 and fixed_lines[-1].strip() != '':
        # Closing backticks
        fixed_lines.append(line)
        # Add blank line after closing code block
        if i + 1 < len(lines) and lines[i + 1].strip() != '':
            fixed_lines.append('')
    else:
        fixed_lines.append(line)
    
    i += 1

content = '\n'.join(fixed_lines)

# Fix 2: Wrap bare URLs in markdown links
# Find URLs not already in links
url_pattern = r'(?<!\[)(?<!\()https?://[^\s\)]+(?!\])'
matches = list(re.finditer(url_pattern, content))
for match in reversed(matches):  # Reverse to maintain positions
    url = match.group(0)
    if '[' not in content[max(0, match.start()-5):match.start()]:
        content = content[:match.start()] + f'[{url}]({url})' + content[match.end():]

# Fix 3: Ensure headings have blank lines before and after
content = re.sub(r'\n(####?\s+)', r'\n\n\1', content)
content = re.sub(r'(####?\s+.*?)\n([^\n])', r'\1\n\n\2', content)

# Fix 4: Ensure lists have blank lines around them
# Before list
content = re.sub(r'([^\n-])\n(-\s+)', r'\1\n\n\2', content)
# After list
content = re.sub(r'(-\s+.*?)\n([^\n-])', r'\1\n\n\2', content)

# Fix 5: Remove duplicate heading names
content = re.sub(r'(### Features)\n(.*?### Features)\n', r'\1 - Part A\n\2', content, count=1)

print('✅ Markdown fixes applied:')
print('   ✓ Added language specifiers to code blocks')
print('   ✓ Added blank lines around code blocks')
print('   ✓ Wrapped bare URLs in links')
print('   ✓ Fixed heading spacing')
print('   ✓ Fixed list spacing')
print('   ✓ Resolved duplicate headings')

# Write back
with open('README.md', 'w', encoding='utf-8') as f:
    f.write(content)

print('\n✅ README.md updated successfully!')
