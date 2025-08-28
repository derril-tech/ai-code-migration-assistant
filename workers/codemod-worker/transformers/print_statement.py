"""
Print Statement Transformer

Converts Python 2 print statements to Python 3 print() function calls.

Example:
  print "Hello, world!"  →  print("Hello, world!")
  print "Hello", "world"  →  print("Hello", "world")
  print >> file, "text"   →  print("text", file=file)
"""

import libcst as cst
from libcst import codemod
from typing import Union


class PrintStatementTransformer(codemod.VisitorBasedCodemodCommand):
    """
    Transformer that converts Python 2 print statements to Python 3 print() calls
    """

    DESCRIPTION = "Convert print statements to print() function calls"

    def leave_Expr(self, original_node: cst.Expr, updated_node: cst.Expr) -> Union[cst.Expr, cst.Call]:
        """
        Transform print statements in expression contexts
        """
        if isinstance(original_node.value, cst.Print):
            return cst.Expr(
                value=self._transform_print_statement(original_node.value)
            )
        return updated_node

    def leave_Print(self, original_node: cst.Print, updated_node: cst.Print) -> cst.Call:
        """
        Transform standalone print statements
        """
        return self._transform_print_statement(original_node)

    def _transform_print_statement(self, print_node: cst.Print) -> cst.Call:
        """
        Core transformation logic for print statements
        """
        args = []

        # Handle the main expression(s) to print
        if print_node.expression:
            args.append(print_node.expression)

        # Handle additional values (comma-separated)
        if print_node.values:
            args.extend(print_node.values)

        # Create keyword arguments for special print options
        kwargs = []

        # Handle file redirection (>> file)
        if print_node.destination:
            kwargs.append(
                cst.Arg(
                    keyword=cst.Name("file"),
                    value=print_node.destination,
                    equal=cst.AssignEqual()
                )
            )

        # Handle no newline (trailing comma)
        if print_node.nl is False:
            kwargs.append(
                cst.Arg(
                    keyword=cst.Name("end"),
                    value=cst.SimpleString('""'),
                    equal=cst.AssignEqual()
                )
            )

        # Create the print() function call
        return cst.Call(
            func=cst.Name("print"),
            args=args,
            keywords=kwargs
        )


class PrintStatementTransformerOld:
    """
    Alternative implementation using string manipulation (for reference)
    """

    def transform(self, content: str, file_path: str) -> str:
        """
        Transform print statements using regex/string manipulation
        """
        import re

        # Pattern 1: print "string" or print 'string'
        pattern1 = r'print\s+([\'"])(.*?)\1'
        content = re.sub(pattern1, r'print(\1\2\1)', content)

        # Pattern 2: print variable or expression
        pattern2 = r'print\s+([^,\n]+)(?=\s*$)'
        content = re.sub(pattern2, r'print(\1)', content)

        # Pattern 3: print "hello", "world" (multiple arguments)
        pattern3 = r'print\s+((?:[^,\n]+,\s*)+[^,\n]+)'
        def replace_multiple(match):
            args = match.group(1).strip()
            return f'print({args})'

        content = re.sub(pattern3, replace_multiple, content)

        # Pattern 4: print >> file, "text"
        pattern4 = r'print\s*>>\s*([^,]+),\s*(.+)'
        content = re.sub(pattern4, r'print(\2, file=\1)', content)

        # Pattern 5: print "text", (with trailing comma - no newline)
        pattern5 = r'print\s+([^,\n]+),(\s*$)'
        content = re.sub(pattern5, r'print(\1, end="")', content)

        return content
