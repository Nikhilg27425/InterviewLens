"""
Starter code for the seeded problems: input parsing and an empty function to fill in.

Never put a working solution here — it is shown to every candidate. Keep in sync with
src/data/problems.js (tests/test_starter_code.py checks that).
"""

STARTER_CODE: dict[str, dict[str, str]] = {
    "two-sum": {
        "JavaScript": r'''const readline = require('readline');
const rl = readline.createInterface({ input: process.stdin });
const lines = [];
rl.on('line', l => lines.push(l.trim()));
rl.on('close', () => {
  const nums = lines[0].split(' ').map(Number);
  const target = Number(lines[1]);
  console.log(twoSum(nums, target).join(' '));
});

function twoSum(nums, target) {
  // Write your solution here
  return [];
}
''',
        "Python": r'''import sys

def two_sum(nums, target):
    # Write your solution here
    return []

lines = sys.stdin.read().split('\n')
nums = list(map(int, lines[0].split()))
target = int(lines[1])
print(' '.join(map(str, two_sum(nums, target))))
''',
        "TypeScript": r'''import * as readline from 'readline';
const rl = readline.createInterface({ input: process.stdin });
const lines: string[] = [];
rl.on('line', (l: string) => lines.push(l.trim()));
rl.on('close', () => {
  const nums = lines[0].split(' ').map(Number);
  const target = Number(lines[1]);
  console.log(twoSum(nums, target).join(' '));
});

function twoSum(nums: number[], target: number): number[] {
  // Write your solution here
  return [];
}
''',
        "Java": r'''import java.util.*;

public class Main {
  public static int[] twoSum(int[] nums, int target) {
    // Write your solution here
    return new int[]{-1, -1};
  }

  public static void main(String[] args) {
    Scanner sc = new Scanner(System.in);
    String[] parts = sc.nextLine().trim().split(" ");
    int target = Integer.parseInt(sc.nextLine().trim());
    int[] nums = Arrays.stream(parts).mapToInt(Integer::parseInt).toArray();
    int[] res = twoSum(nums, target);
    System.out.println(res[0] + " " + res[1]);
  }
}
''',
        "C++": r'''#include <bits/stdc++.h>
using namespace std;

vector<int> twoSum(vector<int>& nums, int target) {
  // Write your solution here
  return {-1, -1};
}

int main() {
  string line; int target;
  getline(cin, line); cin >> target;
  istringstream ss(line);
  vector<int> nums; int x;
  while (ss >> x) nums.push_back(x);
  auto res = twoSum(nums, target);
  cout << res[0] << " " << res[1] << endl;
}
''',
    },
    "valid-parentheses": {
        "JavaScript": r'''const readline = require('readline');
const rl = readline.createInterface({ input: process.stdin });
rl.on('line', s => {
  console.log(String(isValid(s.trim())));
  rl.close();
});

function isValid(s) {
  // Write your solution here
  return false;
}
''',
        "Python": r'''import sys

def is_valid(s):
    # Write your solution here
    return False

s = sys.stdin.readline().strip()
print(str(is_valid(s)).lower())
''',
        "TypeScript": r'''import * as readline from 'readline';
const rl = readline.createInterface({ input: process.stdin });
rl.on('line', (s: string) => {
  console.log(String(isValid(s.trim())));
  rl.close();
});

function isValid(s: string): boolean {
  // Write your solution here
  return false;
}
''',
        "Java": r'''import java.util.*;

public class Main {
  public static boolean isValid(String s) {
    // Write your solution here
    return false;
  }

  public static void main(String[] args) {
    Scanner sc = new Scanner(System.in);
    System.out.println(isValid(sc.nextLine().trim()));
  }
}
''',
        "C++": r'''#include <bits/stdc++.h>
using namespace std;

bool isValid(string s) {
  // Write your solution here
  return false;
}

int main() {
  string s; cin >> s;
  cout << (isValid(s) ? "true" : "false") << endl;
}
''',
    },
    "lru-cache": {
        "JavaScript": r'''const readline = require('readline');
const rl = readline.createInterface({ input: process.stdin });
const lines = [];

class LRUCache {
  constructor(capacity) {
    // Write your solution here
  }
  get(key) {
    return -1;
  }
  put(key, value) {
  }
}

rl.on('line', l => lines.push(l.trim()));
rl.on('close', () => {
  const cache = new LRUCache(parseInt(lines[0]));
  const out = [];
  for (const line of lines.slice(1)) {
    const parts = line.split(' ');
    if (parts[0] === 'get') out.push(cache.get(parseInt(parts[1])));
    else { cache.put(parseInt(parts[1]), parseInt(parts[2])); out.push('null'); }
  }
  console.log(out.join(' '));
});
''',
        "Python": r'''import sys

class LRUCache:
    def __init__(self, capacity):
        # Write your solution here
        pass

    def get(self, key):
        return -1

    def put(self, key, value):
        pass

lines = sys.stdin.read().strip().split('\n')
cache = LRUCache(int(lines[0]))
out = []
for line in lines[1:]:
    parts = line.split()
    if parts[0] == 'get':
        out.append(str(cache.get(int(parts[1]))))
    else:
        cache.put(int(parts[1]), int(parts[2]))
        out.append('null')
print(' '.join(out))
''',
        "TypeScript": r'''import * as readline from 'readline';
const rl = readline.createInterface({ input: process.stdin });
const lines: string[] = [];

class LRUCache {
  constructor(capacity: number) {
    // Write your solution here
  }
  get(key: number): number {
    return -1;
  }
  put(key: number, value: number): void {
  }
}

rl.on('line', (l: string) => lines.push(l.trim()));
rl.on('close', () => {
  const cache = new LRUCache(parseInt(lines[0]));
  const out: string[] = [];
  for (const line of lines.slice(1)) {
    const parts = line.split(' ');
    if (parts[0] === 'get') out.push(String(cache.get(parseInt(parts[1]))));
    else { cache.put(parseInt(parts[1]), parseInt(parts[2])); out.push('null'); }
  }
  console.log(out.join(' '));
});
''',
        "Java": r'''import java.util.*;

class LRUCache {
  LRUCache(int capacity) {
    // Write your solution here
  }

  int get(int key) {
    return -1;
  }

  void put(int key, int value) {
  }
}

public class Main {
  public static void main(String[] args) {
    Scanner sc = new Scanner(System.in);
    LRUCache cache = new LRUCache(Integer.parseInt(sc.nextLine().trim()));
    List<String> out = new ArrayList<>();
    while (sc.hasNextLine()) {
      String[] p = sc.nextLine().trim().split(" ");
      if (p[0].equals("get")) out.add(String.valueOf(cache.get(Integer.parseInt(p[1]))));
      else { cache.put(Integer.parseInt(p[1]), Integer.parseInt(p[2])); out.add("null"); }
    }
    System.out.println(String.join(" ", out));
  }
}
''',
        "C++": r'''#include <bits/stdc++.h>
using namespace std;

class LRUCache {
public:
  LRUCache(int capacity) {
    // Write your solution here
  }

  int get(int key) {
    return -1;
  }

  void put(int key, int value) {
  }
};

int main() {
  string line; getline(cin, line);
  LRUCache cache(stoi(line));
  vector<string> out;
  while (getline(cin, line)) {
    istringstream ss(line); string op; ss >> op;
    if (op == "get") { int k; ss >> k; out.push_back(to_string(cache.get(k))); }
    else { int k, v; ss >> k >> v; cache.put(k, v); out.push_back("null"); }
  }
  for (size_t i = 0; i < out.size(); i++) cout << (i ? " " : "") << out[i];
  cout << endl;
}
''',
    },
}
