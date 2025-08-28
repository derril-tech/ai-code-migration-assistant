"""
CommonJS to ESM Transformer

Converts CommonJS require() statements to ES6 import statements.

Examples:
  const fs = require('fs');  →  import fs from 'fs';
  const { readFile } = require('fs');  →  import { readFile } from 'fs';
  const express = require('express');  →  import express from 'express';
"""

import re
from typing import Dict, List, Tuple


class CommonJSToESMTransformer:
    """
    Transformer that converts CommonJS require() to ES6 imports
    """

    def __init__(self):
        self.imports = []
        self.requires = []

    def transform(self, content: str, file_path: str) -> str:
        """
        Transform CommonJS to ESM
        """
        # Find all require statements
        self._find_requires(content)

        if not self.requires:
            return content

        # Convert requires to imports
        import_statements = self._convert_requires_to_imports()

        # Remove require statements from content
        content = self._remove_require_statements(content)

        # Add import statements at the top
        if import_statements:
            content = '\n'.join(import_statements) + '\n\n' + content

        return content

    def _find_requires(self, content: str):
        """
        Find all require statements in the content
        """
        # Pattern 1: const/let/var = require('module')
        pattern1 = r'(?:const|let|var)\s+(\w+)\s*=\s*require\s*\(\s*[\'"]([^\'"]+)[\'"]\s*\)\s*;?'
        matches1 = re.findall(pattern1, content)

        for var_name, module_name in matches1:
            self.requires.append({
                'type': 'default',
                'variable': var_name,
                'module': module_name,
                'pattern': f'(?:const|let|var)\\s+{var_name}\\s*=\\s*require\\s*\\(\\s*[\'"]{re.escape(module_name)}[\'"]\\s*\\)\\s*;?'
            })

        # Pattern 2: const { ... } = require('module')
        pattern2 = r'const\s*\{\s*([^}]+)\s*\}\s*=\s*require\s*\(\s*[\'"]([^\'"]+)[\'"]\s*\)\s*;?'
        matches2 = re.findall(pattern2, content)

        for destructured_vars, module_name in matches2:
            variables = [var.strip() for var in destructured_vars.split(',')]
            for var in variables:
                # Handle renamed imports like "readFile as read"
                if ' as ' in var:
                    original, alias = var.split(' as ')
                    self.requires.append({
                        'type': 'named',
                        'variable': alias.strip(),
                        'original': original.strip(),
                        'module': module_name,
                        'pattern': f'const\\s*\\{{\\s*[^}}]*{re.escape(var)}[^}}]*\\}}\\s*=\\s*require\\s*\\(\\s*[\'"]{re.escape(module_name)}[\'"]\\s*\\)\\s*;?'
                    })
                else:
                    self.requires.append({
                        'type': 'named',
                        'variable': var,
                        'module': module_name,
                        'pattern': f'const\\s*\\{{\\s*[^}}]*{re.escape(var)}[^}}]*\\}}\\s*=\\s*require\\s*\\(\\s*[\'"]{re.escape(module_name)}[\'"]\\s*\\)\\s*;?'
                    })

    def _convert_requires_to_imports(self) -> List[str]:
        """
        Convert require statements to import statements
        """
        imports = []

        # Group by module
        module_groups = {}
        for req in self.requires:
            module = req['module']
            if module not in module_groups:
                module_groups[module] = []
            module_groups[module].append(req)

        # Convert each module group to imports
        for module, reqs in module_groups.items():
            default_imports = [req for req in reqs if req['type'] == 'default']
            named_imports = [req for req in reqs if req['type'] == 'named']

            # Handle default imports
            if default_imports:
                var_name = default_imports[0]['variable']
                imports.append(f"import {var_name} from '{module}';")

            # Handle named imports
            if named_imports:
                named_vars = []
                for req in named_imports:
                    if 'original' in req:
                        named_vars.append(f"{req['original']} as {req['variable']}")
                    else:
                        named_vars.append(req['variable'])

                if named_vars:
                    imports.append(f"import {{ {', '.join(named_vars)} }} from '{module}';")

        return imports

    def _remove_require_statements(self, content: str) -> str:
        """
        Remove require statements from content
        """
        lines = content.split('\n')
        filtered_lines = []

        for line in lines:
            # Check if this line contains a require statement we need to remove
            should_remove = False
            for req in self.requires:
                if re.search(req['pattern'], line):
                    should_remove = True
                    break

            if not should_remove:
                filtered_lines.append(line)

        return '\n'.join(filtered_lines)


class CommonJSToESMTransformerOld:
    """
    Alternative implementation using more comprehensive regex
    """

    def transform(self, content: str, file_path: str) -> str:
        """
        Transform CommonJS to ESM using regex patterns
        """
        import re

        # Pattern 1: const fs = require('fs'); → import fs from 'fs';
        pattern1 = r'const\s+(\w+)\s*=\s*require\s*\(\s*[\'"]([^\'"]+)[\'"]\s*\)\s*;'
        content = re.sub(pattern1, r"import \1 from '\2';", content)

        # Pattern 2: let/var fs = require('fs'); → import fs from 'fs';
        pattern2 = r'(?:let|var)\s+(\w+)\s*=\s*require\s*\(\s*[\'"]([^\'"]+)[\'"]\s*\)\s*;'
        content = re.sub(pattern2, r"import \1 from '\2';", content)

        # Pattern 3: const { readFile } = require('fs'); → import { readFile } from 'fs';
        pattern3 = r'const\s*\{\s*([^}]+)\s*\}\s*=\s*require\s*\(\s*[\'"]([^\'"]+)[\'"]\s*\)\s*;'
        content = re.sub(pattern3, r"import { \1 } from '\2';", content)

        # Pattern 4: Handle multiple named imports
        # This is more complex and would need additional processing

        # Pattern 5: module.exports = ... → export default ...
        content = re.sub(r'module\.exports\s*=\s*', 'export default ', content)

        # Pattern 6: exports.something = ... → export const something = ...
        # This is tricky and would need more context

        return content
