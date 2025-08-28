"""
Iteritems Transformer

Converts Python 2 .iteritems() method calls to Python 3 .items() calls.

Example:
  dict.iteritems()  →  dict.items()
  my_dict.iteritems()  →  my_dict.items()
"""

import libcst as cst
from libcst import codemod
from typing import Union


class IteritemsTransformer(codemod.VisitorBasedCodemodCommand):
    """
    Transformer that converts .iteritems() to .items()
    """

    DESCRIPTION = "Convert .iteritems() method calls to .items()"

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.Call:
        """
        Transform .iteritems() method calls
        """
        # Check if this is a method call with iteritems
        if (isinstance(original_node.func, cst.Attribute) and
            isinstance(original_node.func.attr, cst.Name) and
            original_node.func.attr.value == "iteritems"):

            # Create new attribute with "items" instead of "iteritems"
            new_attr = cst.Attribute(
                value=original_node.func.value,
                attr=cst.Name("items"),
                dot=original_node.func.dot
            )

            # Return updated call node
            return cst.Call(
                func=new_attr,
                args=original_node.args,
                keywords=original_node.keywords,
                lpar=original_node.lpar,
                rpar=original_node.rpar,
                whitespace_after_func=original_node.whitespace_after_func,
                whitespace_before_args=original_node.whitespace_before_args
            )

        return updated_node


class IteritemsTransformerOld:
    """
    Alternative implementation using string manipulation
    """

    def transform(self, content: str, file_path: str) -> str:
        """
        Transform .iteritems() calls using regex
        """
        import re

        # Pattern: .iteritems()
        pattern = r'\.iteritems\(\)'

        # Replace with .items()
        content = re.sub(pattern, '.items()', content)

        return content
