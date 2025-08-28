"""
Performance benchmark for codemod transformations

Tests the performance requirements:
- 5k files codemodded < 12 min p95
- AST roundtrip validation
- Parallel processing efficiency
"""

import time
import tempfile
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import statistics
import libcst as cst

from transformers.print_statement import PrintStatementTransformer
from transformers.iteritems import IteritemsTransformer
from transformers.urllib2_requests import Urllib2Transformer


class CodemodBenchmark:
    """Benchmark codemod performance"""

    def __init__(self):
        self.transformers = [
            PrintStatementTransformer(),
            IteritemsTransformer(),
            Urllib2Transformer(),
        ]

    def generate_test_files(self, count: int, temp_dir: Path) -> list:
        """Generate test files with various Python 2 patterns"""
        test_files = []

        patterns = [
            # Print statements
            'print "Hello, world!"\n',
            'print "Name:", name, "Age:", age\n',
            'print >> file, "Error message"\n',
            'print "No newline",\n',

            # Dictionary iterations
            'for k, v in data.iteritems():\n    print k, v\n',
            'items = my_dict.iteritems()\n',

            # urllib2 usage
            'import urllib2\nresponse = urllib2.urlopen(url)\n',
            'from urllib2 import urlopen\nresult = urlopen("http://example.com")\n',

            # Mixed patterns
            '''import urllib2

def process_data(data):
    print "Processing", len(data), "items"
    for key, value in data.iteritems():
        print "Key:", key, "Value:", value
        try:
            response = urllib2.urlopen(value)
            print "Fetched successfully"
        except:
            print >> sys.stderr, "Error fetching", value
''',
        ]

        for i in range(count):
            file_path = temp_dir / f'test_file_{i:04d}.py'
            pattern = patterns[i % len(patterns)]
            file_path.write_text(pattern)
            test_files.append(file_path)

        return test_files

    def benchmark_single_file(self, file_path: Path) -> dict:
        """Benchmark transformation of a single file"""
        start_time = time.time()

        try:
            content = file_path.read_text()

            # Apply all transformations
            result = content
            for transformer in self.transformers:
                tree = cst.parse_module(result)
                new_tree = transformer.transform_module(tree)
                result = new_tree.code

            # Validate AST roundtrip
            cst.parse_module(result)

            end_time = time.time()
            processing_time = end_time - start_time

            return {
                'file': str(file_path),
                'success': True,
                'processing_time': processing_time,
                'original_size': len(content),
                'transformed_size': len(result),
                'error': None
            }

        except Exception as e:
            end_time = time.time()
            return {
                'file': str(file_path),
                'success': False,
                'processing_time': time.time() - start_time,
                'original_size': len(file_path.read_text()) if file_path.exists() else 0,
                'transformed_size': 0,
                'error': str(e)
            }

    def benchmark_sequential(self, files: list) -> dict:
        """Benchmark sequential processing"""
        print(f"Running sequential benchmark on {len(files)} files...")

        start_time = time.time()
        results = []

        for file_path in files:
            result = self.benchmark_single_file(file_path)
            results.append(result)

        end_time = time.time()
        total_time = end_time - start_time

        successful = [r for r in results if r['success']]
        failed = [r for r in results if not r['success']]

        processing_times = [r['processing_time'] for r in results]

        return {
            'mode': 'sequential',
            'total_files': len(files),
            'successful': len(successful),
            'failed': len(failed),
            'total_time': total_time,
            'avg_time_per_file': statistics.mean(processing_times),
            'median_time_per_file': statistics.median(processing_times),
            'p95_time_per_file': statistics.quantiles(processing_times, n=20)[18],  # 95th percentile
            'min_time_per_file': min(processing_times),
            'max_time_per_file': max(processing_times),
            'files_per_second': len(files) / total_time,
            'errors': [r['error'] for r in failed if r['error']]
        }

    def benchmark_parallel(self, files: list, max_workers: int = 4) -> dict:
        """Benchmark parallel processing"""
        print(f"Running parallel benchmark on {len(files)} files with {max_workers} workers...")

        start_time = time.time()

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(self.benchmark_single_file, file_path) for file_path in files]
            results = [future.result() for future in futures]

        end_time = time.time()
        total_time = end_time - start_time

        successful = [r for r in results if r['success']]
        failed = [r for r in results if not r['success']]

        processing_times = [r['processing_time'] for r in results]

        return {
            'mode': f'parallel_{max_workers}',
            'total_files': len(files),
            'successful': len(successful),
            'failed': len(failed),
            'total_time': total_time,
            'avg_time_per_file': statistics.mean(processing_times),
            'median_time_per_file': statistics.median(processing_times),
            'p95_time_per_file': statistics.quantiles(processing_times, n=20)[18],
            'min_time_per_file': min(processing_times),
            'max_time_per_file': max(processing_times),
            'files_per_second': len(files) / total_time,
            'errors': [r['error'] for r in failed if r['error']]
        }

    def run_comprehensive_benchmark(self):
        """Run comprehensive benchmark suite"""
        print("🚀 Starting Codemod Performance Benchmark")
        print("=" * 50)

        # Test different file counts
        file_counts = [100, 500, 1000, 5000]

        results = []

        for count in file_counts:
            print(f"\n📊 Testing with {count} files")
            print("-" * 30)

            with tempfile.TemporaryDirectory() as temp_dir:
                temp_path = Path(temp_dir)

                # Generate test files
                files = self.generate_test_files(count, temp_path)

                # Sequential benchmark
                seq_result = self.benchmark_sequential(files)
                results.append(seq_result)

                print(f"Sequential: {seq_result['total_time']:.2f}s "
                      f"({seq_result['files_per_second']:.1f} files/sec)")

                # Parallel benchmarks
                for workers in [2, 4, 8]:
                    par_result = self.benchmark_parallel(files, workers)
                    results.append(par_result)

                    print(f"Parallel-{workers}: {par_result['total_time']:.2f}s "
                          f"({par_result['files_per_second']:.1f} files/sec)")

                    # Check SLO compliance for 5k files
                    if count == 5000:
                        slo_met = par_result['total_time'] < 720  # 12 minutes
                        status = "✅ MET" if slo_met else "❌ FAILED"
                        print(f"  SLO (5k files < 12min): {status}")

        # Generate report
        self.generate_report(results)

    def generate_report(self, results):
        """Generate performance report"""
        print("\n📈 PERFORMANCE REPORT")
        print("=" * 50)

        print("<20")
        print("-" * 70)

        for result in results:
            mode = result['mode']
            total_time = result['total_time']
            files_per_sec = result['files_per_second']
            success_rate = (result['successful'] / result['total_files']) * 100

            print("<20")

        print("\n🎯 SLO COMPLIANCE CHECK")
        print("-" * 30)

        # Check 5k file benchmarks
        slo_5k_results = [r for r in results if r['total_files'] == 5000]

        for result in slo_5k_results:
            slo_met = result['total_time'] < 720  # 12 minutes
            status = "✅ MET" if slo_met else "❌ FAILED"
            margin = abs(result['total_time'] - 720)

            print(f"{result['mode']}: {status} "
                  f"({margin:.1f}s {'under' if slo_met else 'over'} limit)")

        # Check AST validity
        print("\n🔍 AST VALIDITY CHECK")
        print("-" * 25)

        all_failed = sum(r['failed'] for r in results)
        total_files = sum(r['total_files'] for r in results)

        if all_failed == 0:
            print("✅ All transformations maintained AST validity")
        else:
            error_rate = (all_failed / total_files) * 100
            print(f"⚠️  {all_failed} files failed AST validation ({error_rate:.2f}%)")


def main():
    """Main benchmark function"""
    benchmark = CodemodBenchmark()
    benchmark.run_comprehensive_benchmark()


if __name__ == '__main__':
    main()
