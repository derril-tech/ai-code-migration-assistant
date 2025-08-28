"""
F-String Transformer

Converts Python string formatting to f-strings where safe.

Examples:
  "Hello {}".format(name)  →  f"Hello {name}"
  "Hello %s" % name  →  f"Hello {name}"
  "{} + {} = {}".format(a, b, a+b)  →  f"{a} + {b} = {a+b}"
"""

import libcst as cst
from libcst import codemod
from typing import Union
import re


class FStringTransformer(codemod.VisitorBasedCodemodCommand):
    """
    Transformer that converts string formatting to f-strings
    """

    DESCRIPTION = "Convert string formatting to f-strings where safe"

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.Call:
        """
        Transform .format() calls to f-strings
        """
        # Check if this is a string.format() call
        if (isinstance(original_node.func, cst.Attribute) and
            isinstance(original_node.func.attr, cst.Name) and
            original_node.func.attr.value == "format" and
            isinstance(original_node.func.value, cst.SimpleString)):

            # Try to convert to f-string
            f_string = self._convert_format_to_fstring(
                original_node.func.value.value,
                original_node.args
            )

            if f_string:
                return cst.SimpleString(f_string)

        return updated_node

    def leave_BinaryOperation(self, original_node: cst.BinaryOperation, updated_node: cst.BinaryOperation) -> Union[cst.BinaryOperation, cst.SimpleString]:
        """
        Transform % formatting to f-strings
        """
        # Check if this is a string % operation
        if (isinstance(original_node.operator, cst.Modulo) and
            isinstance(original_node.left, cst.SimpleString)):

            # Try to convert to f-string
            f_string = self._convert_percent_to_fstring(
                original_node.left.value,
                original_node.right
            )

            if f_string:
                return cst.SimpleString(f_string)

        return updated_node

    def _convert_format_to_fstring(self, template: str, args: list) -> str:
        """
        Convert format string and arguments to f-string
        """
        try:
            # Remove quotes from template
            if template.startswith(('"""', "'''")):
                template_content = template[3:-3]
                quote_type = template[:3]
            elif template.startswith(('"', "'")):
                template_content = template[1:-1]
                quote_type = template[0]
            else:
                return None

            # Simple positional format conversion
            # This is a simplified version - full implementation would be more complex
            if '{}' in template_content and len(args) == 1:
                # Simple case: "Hello {}".format(name) -> f"Hello {name}"
                f_string_content = template_content.replace('{}', f'{{{args[0]}}}')
                return f'f{quote_type}{f_string_content}{quote_type}'

            # For now, only handle simple cases
            # A full implementation would need to handle:
            # - Named parameters
            # - Positional indices
            # - Format specifications
            # - Complex expressions

        except Exception:
            pass

        return None

    def _convert_percent_to_fstring(self, template: str, values: cst.BaseExpression) -> str:
        """
        Convert % formatting to f-string
        """
        try:
            # Remove quotes from template
            if template.startswith(('"""', "'''")):
                template_content = template[3:-3]
                quote_type = template[:3]
            elif template.startswith(('"', "'")):
                template_content = template[1:-1]
                quote_type = template[0]
            else:
                return None

            # Simple %s, %d conversions
            # This is a simplified version
            if '%s' in template_content and isinstance(values, cst.Name):
                # Simple case: "Hello %s" % name -> f"Hello {name}"
                f_string_content = template_content.replace('%s', f'{{{values.value}}}')
                return f'f{quote_type}{f_string_content}{quote_type}'

            # Handle tuples for multiple values
            if isinstance(values, cst.Tuple):
                placeholders = ['%s', '%d', '%g', '%f']
                f_string_content = template_content

                for i, element in enumerate(values.elements):
                    if i < len(placeholders):
                        placeholder = placeholders[i]
                        if placeholder in f_string_content:
                            if isinstance(element.value, cst.Name):
                                f_string_content = f_string_content.replace(
                                    placeholder,
                                    f'{{{element.value.value}}}',
                                    1
                                )

                if f_string_content != template_content:
                    return f'f{quote_type}{f_string_content}{quote_type}'

        except Exception:
            pass

        return None


class FStringTransformerOld:
    """
    Alternative implementation using string manipulation
    """

    def transform(self, content: str, file_path: str) -> str:
        """
        Transform string formatting to f-strings using regex
        """
        import re

        # Pattern 1: Simple format() calls
        # "Hello {}".format(name) -> f"Hello {name}"
        pattern1 = r'"([^"]*)\{\}([^"]*)"\.format\(([^)]+)\)'
        def replace_simple_format(match):
            prefix = match.group(1)
            suffix = match.group(2)
            var = match.group(3).strip()
            return f'f"{prefix}{{{var}}}{suffix}"'

        content = re.sub(pattern1, replace_simple_format, content)

        # Handle single quotes too
        pattern1_single = r"'([^']*)\{\}([^']*)'\.format\(([^)]+)\)"
        def replace_simple_format_single(match):
            prefix = match.group(1)
            suffix = match.group(2)
            var = match.group(3).strip()
            return f"f'{prefix}{{{var}}}{suffix}'"

        content = re.sub(pattern1_single, replace_simple_format_single, content)

        # Pattern 2: Simple % formatting
        # "Hello %s" % name -> f"Hello {name}"
        pattern2 = r'"([^"]*)%s([^"]*)"\s*%\s*([^,\s)]+)'
        def replace_percent_format(match):
            prefix = match.group(1)
            suffix = match.group(2)
            var = match.group(3).strip()
            return f'f"{prefix}{{{var}}}{suffix}"'

        content = re.sub(pattern2, replace_percent_format, content)

        return content
