"""
Test suite for codemod transformations

Validates that transformations produce correct output and maintain AST validity.
"""

import unittest
import tempfile
import os
from pathlib import Path
import libcst as cst

from transformers.print_statement import PrintStatementTransformer
from transformers.iteritems import IteritemsTransformer
from transformers.urllib2_requests import Urllib2Transformer
from transformers.f_strings import FStringTransformer
from transformers.commonjs_to_esm import CommonJSToESMTransformer


class TestPrintStatementTransformer(unittest.TestCase):
    """Test cases for print statement transformation"""

    def setUp(self):
        self.transformer = PrintStatementTransformer()

    def test_simple_print_statement(self):
        """Test conversion of simple print statement"""
        source = 'print "Hello, world!"'
        expected = 'print("Hello, world!")'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)

    def test_print_with_multiple_args(self):
        """Test conversion of print with multiple arguments"""
        source = 'print "Hello", name, "!"'
        expected = 'print("Hello", name, "!")'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)

    def test_print_with_trailing_comma(self):
        """Test conversion of print with trailing comma (no newline)"""
        source = 'print "Hello",'
        expected = 'print("Hello", end="")'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)

    def test_print_with_file_redirection(self):
        """Test conversion of print with file redirection"""
        source = 'print >> file, "Hello"'
        expected = 'print("Hello", file=file)'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)


class TestIteritemsTransformer(unittest.TestCase):
    """Test cases for iteritems transformation"""

    def setUp(self):
        self.transformer = IteritemsTransformer()

    def test_simple_iteritems(self):
        """Test conversion of simple .iteritems() call"""
        source = 'for k, v in d.iteritems(): pass'
        expected = 'for k, v in d.items(): pass'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)

    def test_method_call_iteritems(self):
        """Test conversion in method call context"""
        source = 'items = my_dict.iteritems()'
        expected = 'items = my_dict.items()'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)


class TestUrllib2Transformer(unittest.TestCase):
    """Test cases for urllib2 transformation"""

    def setUp(self):
        self.transformer = Urllib2Transformer()

    def test_urllib2_import(self):
        """Test conversion of urllib2 import"""
        source = 'import urllib2'
        expected = 'import requests'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)

    def test_urllib2_urlopen(self):
        """Test conversion of urllib2.urlopen()"""
        source = 'response = urllib2.urlopen(url)'
        expected = 'response = requests.get(url)'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)


class TestFStringTransformer(unittest.TestCase):
    """Test cases for f-string transformation"""

    def setUp(self):
        self.transformer = FStringTransformer()

    def test_simple_format(self):
        """Test simple string format conversion"""
        source = 'name = "World"\nmessage = "Hello {}".format(name)'
        expected = 'name = "World"\nmessage = f"Hello {name}"'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)

    def test_percent_formatting(self):
        """Test percent formatting conversion"""
        source = 'name = "World"\nmessage = "Hello %s" % name'
        expected = 'name = "World"\nmessage = f"Hello {name}"'

        result = self.transformer.transform_module(cst.parse_module(source))
        self.assertEqual(result.code.strip(), expected)


class TestCommonJSToESMTransformer(unittest.TestCase):
    """Test cases for CommonJS to ESM transformation"""

    def setUp(self):
        self.transformer = CommonJSToESMTransformer()

    def test_simple_require(self):
        """Test conversion of simple require statement"""
        source = 'const fs = require(\'fs\');'
        expected = 'import fs from \'fs\';'

        result = self.transformer.transform(source, 'test.js')
        self.assertEqual(result.strip(), expected)

    def test_destructuring_require(self):
        """Test conversion of destructuring require"""
        source = 'const { readFile, writeFile } = require(\'fs\');'
        expected = 'import { readFile, writeFile } from \'fs\';'

        result = self.transformer.transform(source, 'test.js')
        self.assertEqual(result.strip(), expected)


class TestTransformationPipeline(unittest.TestCase):
    """Test the complete transformation pipeline"""

    def test_python2_to_python3_pipeline(self):
        """Test complete Python 2 to 3 transformation pipeline"""
        source = '''
import urllib2

def greet(name):
    print "Hello", name, "!"
    return "Greeting sent"

def process_dict(data):
    for key, value in data.iteritems():
        print "Key:", key, "Value:", value
'''

        expected = '''
import requests

def greet(name):
    print("Hello", name, "!")
    return "Greeting sent"

def process_dict(data):
    for key, value in data.items():
        print("Key:", key, "Value:", value)
'''

        # Apply transformations in sequence
        transformers = [
            Urllib2Transformer(),
            PrintStatementTransformer(),
            IteritemsTransformer(),
        ]

        result = source
        for transformer in transformers:
            tree = cst.parse_module(result)
            new_tree = transformer.transform_module(tree)
            result = new_tree.code

        # Verify result
        self.assertEqual(result.strip(), expected.strip())

    def test_ast_validity(self):
        """Test that transformations maintain AST validity"""
        test_cases = [
            'print "Hello"',
            'for k, v in d.iteritems(): pass',
            'import urllib2',
            'urllib2.urlopen(url)',
        ]

        transformers = [
            PrintStatementTransformer(),
            IteritemsTransformer(),
            Urllib2Transformer(),
        ]

        for source in test_cases:
            with self.subTest(source=source):
                # Parse original
                original_tree = cst.parse_module(source)

                # Apply all transformations
                result = source
                for transformer in transformers:
                    try:
                        tree = cst.parse_module(result)
                        new_tree = transformer.transform_module(tree)
                        result = new_tree.code

                        # Verify result is still valid Python
                        cst.parse_module(result)
                    except Exception as e:
                        self.fail(f"Transformation failed for '{source}': {e}")


class TestGoldenFiles(unittest.TestCase):
    """Test against golden files (expected outputs)"""

    def setUp(self):
        self.test_dir = Path(__file__).parent / 'golden_files'
        self.test_dir.mkdir(exist_ok=True)

    def test_print_transformation_golden(self):
        """Test print transformation against golden file"""
        input_file = self.test_dir / 'print_input.py'
        expected_file = self.test_dir / 'print_expected.py'

        if input_file.exists() and expected_file.exists():
            input_code = input_file.read_text()
            expected_code = expected_file.read_text()

            transformer = PrintStatementTransformer()
            tree = cst.parse_module(input_code)
            result = transformer.transform_module(tree)

            self.assertEqual(result.code.strip(), expected_code.strip())


if __name__ == '__main__':
    unittest.main()
