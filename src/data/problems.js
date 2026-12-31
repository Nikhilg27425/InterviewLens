/**
 * Problem bank with real Judge0-compatible test cases.
 *
 * Each test case has:
 *   stdin    — what is piped into the program via standard input
 *   expected — the exact stdout we expect (trimmed)
 *   label    — human-readable description shown in the UI
 *
 * Starter code for each language reads from stdin, calls the function,
 * and prints the result — so Judge0 can do exact output comparison.
 * It must never contain a working solution: every candidate sees it.
 */

export const PROBLEMS = [
  // ─────────────────────────────────────────────────────────────────────────
  {
    id: 1,
    slug: 'two-sum',
    title: 'Two Sum',
    difficulty: 'Easy',
    points: 15,
    description: `Given an array of integers <code>nums</code> and an integer <code>target</code>, return the indices of the two numbers such that they add up to <code>target</code>.<br/><br/>You may assume each input has exactly one solution. You may not use the same element twice. Return the answer in any order.`,
    examples: [
      { input: 'nums = [2,7,11,15], target = 9', output: '[0,1]', explanation: 'nums[0] + nums[1] == 9' },
      { input: 'nums = [3,2,4], target = 6',     output: '[1,2]', explanation: 'nums[1] + nums[2] == 6' },
    ],
    constraints: [
      '2 ≤ nums.length ≤ 10⁴',
      '-10⁹ ≤ nums[i] ≤ 10⁹',
      '-10⁹ ≤ target ≤ 10⁹',
      'Only one valid answer exists.',
    ],
    testCases: [
      { label: 'nums=[2,7,11,15], target=9',  stdin: '2 7 11 15\n9',  expected: '0 1' },
      { label: 'nums=[3,2,4], target=6',       stdin: '3 2 4\n6',      expected: '1 2' },
      { label: 'nums=[3,3], target=6',         stdin: '3 3\n6',        expected: '0 1' },
    ],
    customTestDefault: '2 7 11 15\n9',
    starterCode: {
      JavaScript: `const readline = require('readline');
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
`,

      Python: `import sys

def two_sum(nums, target):
    # Write your solution here
    return []

lines = sys.stdin.read().split('\\n')
nums = list(map(int, lines[0].split()))
target = int(lines[1])
print(' '.join(map(str, two_sum(nums, target))))
`,

      TypeScript: `import * as readline from 'readline';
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
`,

      Java: `import java.util.*;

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
`,

      'C++': `#include <bits/stdc++.h>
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
`,
    },
  },

  // ─────────────────────────────────────────────────────────────────────────
  {
    id: 2,
    slug: 'valid-parentheses',
    title: 'Valid Parentheses',
    difficulty: 'Easy',
    points: 15,
    description: `Given a string <code>s</code> containing only <code>'('</code>, <code>')'</code>, <code>'{'</code>, <code>'}'</code>, <code>'['</code> and <code>']'</code>, determine if the input string is valid.<br/><br/>An input string is valid if open brackets are closed by the same type of bracket and in the correct order.`,
    examples: [
      { input: 's = "()"',      output: 'true'  },
      { input: 's = "()[]{}"',  output: 'true'  },
      { input: 's = "(]"',      output: 'false' },
    ],
    constraints: [
      '1 ≤ s.length ≤ 10⁴',
      "s consists of parentheses only '()[]{}'",
    ],
    testCases: [
      { label: '"()"',      stdin: '()',      expected: 'true'  },
      { label: '"()[]{}"',  stdin: '()[]{}'  , expected: 'true'  },
      { label: '"(]"',      stdin: '(]',      expected: 'false' },
      { label: '"([)]"',    stdin: '([)]',    expected: 'false' },
      { label: '"{[]}"',    stdin: '{[]}',    expected: 'true'  },
    ],
    customTestDefault: '()[]{}',
    starterCode: {
      JavaScript: `const readline = require('readline');
const rl = readline.createInterface({ input: process.stdin });
rl.on('line', s => {
  console.log(String(isValid(s.trim())));
  rl.close();
});

function isValid(s) {
  // Write your solution here
  return false;
}
`,

      Python: `import sys

def is_valid(s):
    # Write your solution here
    return False

s = sys.stdin.readline().strip()
print(str(is_valid(s)).lower())
`,

      TypeScript: `import * as readline from 'readline';
const rl = readline.createInterface({ input: process.stdin });
rl.on('line', (s: string) => {
  console.log(String(isValid(s.trim())));
  rl.close();
});

function isValid(s: string): boolean {
  // Write your solution here
  return false;
}
`,

      Java: `import java.util.*;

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
`,

      'C++': `#include <bits/stdc++.h>
using namespace std;

bool isValid(string s) {
  // Write your solution here
  return false;
}

int main() {
  string s; cin >> s;
  cout << (isValid(s) ? "true" : "false") << endl;
}
`,
    },
  },

  // ─────────────────────────────────────────────────────────────────────────
  {
    id: 3,
    slug: 'lru-cache',
    title: 'LRU Cache',
    difficulty: 'Medium',
    points: 30,
    description: `Design a data structure that follows the constraints of a <strong>Least Recently Used (LRU) cache</strong>.<br/><br/>Implement <code>LRUCache(capacity)</code>, <code>get(key)</code> — return the value or <code>-1</code> if not found, and <code>put(key, value)</code> — insert or update, evicting the LRU key when at capacity.`,
    examples: [
      {
        input: 'LRUCache(2) → put(1,1) → put(2,2) → get(1) → put(3,3) → get(2) → put(4,4) → get(1) → get(3) → get(4)',
        output: 'null null 1 null -1 null -1 3 4',
        explanation: 'After put(3,3) key 2 is evicted; after put(4,4) key 1 is evicted.',
      },
    ],
    constraints: [
      '1 ≤ capacity ≤ 3000',
      '0 ≤ key ≤ 10⁴',
      '0 ≤ value ≤ 10⁵',
      'At most 2 × 10⁵ calls to get and put.',
    ],
    testCases: [
      {
        label: 'cap=2, standard sequence',
        stdin: '2\nput 1 1\nput 2 2\nget 1\nput 3 3\nget 2\nput 4 4\nget 1\nget 3\nget 4',
        expected: 'null null 1 null -1 null -1 3 4',
      },
      {
        label: 'cap=1, overwrite',
        stdin: '1\nput 2 1\nget 2\nput 3 2\nget 2\nget 3',
        expected: 'null 1 null -1 2',
      },
    ],
    customTestDefault: '2\nput 1 1\nput 2 2\nget 1\nput 3 3\nget 2',
    starterCode: {
      JavaScript: `const readline = require('readline');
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
`,

      Python: `import sys

class LRUCache:
    def __init__(self, capacity):
        # Write your solution here
        pass

    def get(self, key):
        return -1

    def put(self, key, value):
        pass

lines = sys.stdin.read().strip().split('\\n')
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
`,

      TypeScript: `import * as readline from 'readline';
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
`,

      Java: `import java.util.*;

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
`,

      'C++': `#include <bits/stdc++.h>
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
`,
    },
  },
]
