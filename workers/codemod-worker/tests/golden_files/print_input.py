# Test file for print statement transformation
# This file contains Python 2 style print statements

def greet(name):
    print "Hello,", name, "!"

def debug_info():
    print "Debug: value =", 42
    print >> sys.stderr, "Error occurred"

def simple_message():
    print "This is a simple message"

# Multiple arguments
print "Name:", "John", "Age:", 30

# With trailing comma (no newline)
for i in range(3):
    print i,
