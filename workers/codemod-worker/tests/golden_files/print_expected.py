# Test file for print statement transformation
# This file contains Python 3 style print function calls

def greet(name):
    print("Hello,", name, "!")

def debug_info():
    print("Debug: value =", 42)
    print("Error occurred", file=sys.stderr)

def simple_message():
    print("This is a simple message")

# Multiple arguments
print("Name:", "John", "Age:", 30)

# With trailing comma (no newline)
for i in range(3):
    print(i, end="")
