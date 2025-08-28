"""
Urllib2 to Requests Transformer

Converts Python 2 urllib2 imports and usage to Python 3 requests library.

Examples:
  import urllib2  →  import requests
  urllib2.urlopen(url)  →  requests.get(url)
  urllib2.Request(url)  →  requests.Request('GET', url)
"""

import libcst as cst
from libcst import codemod
from typing import Union, List


class Urllib2Transformer(codemod.VisitorBasedCodemodCommand):
    """
    Transformer that converts urllib2 usage to requests
    """

    DESCRIPTION = "Convert urllib2 imports and usage to requests library"

    def __init__(self, context: codemod.CodemodContext) -> None:
        super().__init__(context)
        self.has_urllib2_import = False

    def leave_Import(self, original_node: cst.Import, updated_node: cst.Import) -> Union[cst.Import, cst.ImportFrom]:
        """
        Transform urllib2 imports
        """
        for alias in original_node.names:
            if isinstance(alias.name, cst.Name) and alias.name.value == "urllib2":
                self.has_urllib2_import = True
                # Convert to requests import
                return cst.Import(
                    names=[cst.ImportAlias(name=cst.Name("requests"))]
                )
        return updated_node

    def leave_ImportFrom(self, original_node: cst.ImportFrom, updated_node: cst.ImportFrom) -> cst.ImportFrom:
        """
        Transform from urllib2 imports
        """
        if (isinstance(original_node.module, cst.Name) and
            original_node.module.value == "urllib2"):

            self.has_urllib2_import = True

            # Convert common urllib2 imports to requests equivalents
            requests_imports = []
            for alias in original_node.names:
                if isinstance(alias.name, cst.Name):
                    name = alias.name.value
                    if name == "urlopen":
                        # urlopen doesn't have a direct requests equivalent
                        # We'll handle this in the function call transformation
                        requests_imports.append(cst.ImportAlias(name=cst.Name("requests")))
                    elif name == "Request":
                        requests_imports.append(cst.ImportAlias(name=cst.Name("requests")))
                    else:
                        # For other imports, keep as-is but add requests
                        requests_imports.append(alias)

            if requests_imports:
                return cst.ImportFrom(
                    module=cst.Name("requests"),
                    names=requests_imports
                )

        return updated_node

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.Call:
        """
        Transform urllib2 function calls
        """
        # Handle urllib2.urlopen() calls
        if (isinstance(original_node.func, cst.Attribute) and
            isinstance(original_node.func.value, cst.Name) and
            original_node.func.value.value == "urllib2" and
            isinstance(original_node.func.attr, cst.Name) and
            original_node.func.attr.value == "urlopen"):

            # Convert to requests.get()
            return cst.Call(
                func=cst.Attribute(
                    value=cst.Name("requests"),
                    attr=cst.Name("get")
                ),
                args=original_node.args,
                keywords=original_node.keywords
            )

        # Handle urllib2.Request() calls
        if (isinstance(original_node.func, cst.Attribute) and
            isinstance(original_node.func.value, cst.Name) and
            original_node.func.value.value == "urllib2" and
            isinstance(original_node.func.attr, cst.Name) and
            original_node.func.attr.value == "Request"):

            # Convert to requests.Request()
            return cst.Call(
                func=cst.Attribute(
                    value=cst.Name("requests"),
                    attr=cst.Name("Request")
                ),
                args=original_node.args,
                keywords=original_node.keywords
            )

        return updated_node


class Urllib2TransformerOld:
    """
    Alternative implementation using string manipulation
    """

    def transform(self, content: str, file_path: str) -> str:
        """
        Transform urllib2 usage to requests using regex
        """
        import re

        # Replace imports
        content = re.sub(r'^import urllib2$', 'import requests', content, flags=re.MULTILINE)
        content = re.sub(r'^from urllib2 import', 'from requests import', content, flags=re.MULTILINE)

        # Replace function calls
        content = re.sub(r'urllib2\.urlopen\(', 'requests.get(', content)
        content = re.sub(r'urllib2\.Request\(', 'requests.Request(', content)

        # Handle common urllib2.urlopen patterns
        # urllib2.urlopen(url).read() -> requests.get(url).content
        content = re.sub(r'urllib2\.urlopen\(([^)]+)\)\.read\(\)',
                        r'requests.get(\1).content', content)

        # urllib2.urlopen(url).getcode() -> requests.get(url).status_code
        content = re.sub(r'urllib2\.urlopen\(([^)]+)\)\.getcode\(\)',
                        r'requests.get(\1).status_code', content)

        return content
