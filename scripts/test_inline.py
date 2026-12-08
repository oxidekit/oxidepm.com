import unittest

from build import inline


class InlineLinks(unittest.TestCase):
    def test_link_text_with_code_renders_code_inside_the_link(self):
        self.assertEqual(inline("Both take [`--dry-run`](/docs/commands/dry-run/)."),
                         'Both take <a href="/docs/commands/dry-run/"><code>--dry-run</code></a>.')
        self.assertEqual(inline("The [`watch` service](/docs/#file-watching) restarts."),
                         'The <a href="/docs/#file-watching"><code>watch</code> service</a> restarts.')

    def test_code_in_link_text_may_hold_brackets_and_markup(self):
        self.assertEqual(inline("Set [`[apps.adapters.watch]`](/a/) or [`git-start <url>`](/b/)."),
                         'Set <a href="/a/"><code>[apps.adapters.watch]</code></a> '
                         'or <a href="/b/"><code>git-start &lt;url&gt;</code></a>.')

    def test_code_inside_and_outside_links_on_one_line(self):
        self.assertEqual(inline("Run `stop`, see [`--dry-run`](/d/), then `start` and [the log](/l/)."),
                         'Run <code>stop</code>, see <a href="/d/"><code>--dry-run</code></a>, '
                         'then <code>start</code> and <a href="/l/">the log</a>.')

    def test_link_syntax_inside_code_stays_code(self):
        self.assertEqual(inline("Write `[text](/url/)` or `[`."),
                         "Write <code>[text](/url/)</code> or <code>[</code>.")


if __name__ == "__main__":
    unittest.main()
