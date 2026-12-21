from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from devlens.code import analyze_code
from devlens.code.plugin import RawImport, Repository, Resolution
from devlens.code.ruby import RubyPlugin, RubyResolver
from devlens.report import (
    Dependency,
    DependencyScope,
    Ecosystem,
    FileEntry,
    FileStatus,
    ImportKind,
)

PLUGIN = RubyPlugin()


def parse(source: str) -> tuple[list[RawImport], dict[str, tuple[int, int]]]:
    parsed = PLUGIN.parse("x.rb", dedent(source).encode())
    return parsed.imports, {f.name: (f.line, f.complexity) for f in parsed.functions}


def complexities(source: str) -> dict[str, int]:
    return {name: c for name, (_, c) in parse(source)[1].items()}


# -------------------------------------------------------------------------------------- imports


def test_require_forms() -> None:
    imports, _ = parse(
        """\
        require "json"
        require 'net/http'
        require_relative "../lib/tool"
        require_relative 'helper.rb'
        require File.expand_path("../config/environment", __FILE__)
        require File.expand_path("support/a", __dir__)
        require File.join(File.dirname(__FILE__), "b", "c")
        require File.dirname(__FILE__) + "/d"
        require name
        require "x#{y}"
        load "not_a_require.rb"
        object.require "not_either"
        """
    )
    assert [(i.line, i.module, i.form) for i in imports if i.form != "constant"] == [
        (1, "json", "require"),
        (2, "net/http", "require"),
        (3, "../lib/tool", "require_relative"),
        (4, "helper.rb", "require_relative"),
        (5, "config/environment", "require_relative"),
        (6, "support/a", "require_relative"),
        (7, "b/c", "require_relative"),
        (8, "d", "require_relative"),
    ]


def test_constants_with_their_nesting() -> None:
    imports, _ = parse(
        """\
        module Admin
          class UsersController < ApplicationController
            include Concerns::Auditable
            LIMIT = 10

            def index
              User.where(limit: LIMIT).map { Admin::Report.new(_1) }
              ::Rails.logger
              Integer("1")
              self.class::OTHER
              User.first
            end
          end
        end
        class Admin::Compact
          Helper
        end
        """
    )
    found = [(i.line, i.module, i.nesting) for i in imports if i.form == "constant"]
    inside = ("Admin::UsersController", "Admin")
    assert found == [
        (2, "ApplicationController", inside),
        (3, "Concerns::Auditable", inside),
        (7, "Admin::Report", inside),
        (7, "LIMIT", inside),
        (7, "User", inside),
        (8, "::Rails", ()),
        # ``class Admin::Compact`` does not open ``Admin``: Ruby does not look there.
        (16, "Helper", ("Admin::Compact",)),
    ]


def test_definitions() -> None:
    parsed = PLUGIN.parse(
        "x.rb",
        dedent(
            """\
            module Shop
              VERSION = "1"
              class Cart; end
              class ::TopLevel; end
              Point = Struct.new(:x) do
                def norm = x
              end
              Shop::Other = 1
              class Shop::Item; end
            end
            """
        ).encode(),
    )
    assert parsed.definitions == (
        "Shop",
        "Shop::Cart",
        "Shop::Item",
        "Shop::Other",
        "Shop::Point",
        "Shop::VERSION",
        "TopLevel",
    )
    assert [f.name for f in parsed.functions] == ["Shop::Point#norm"]


# ------------------------------------------------------------------------------------ functions


def test_function_names() -> None:
    _, functions = parse(
        """\
        def helper; end
        module Billing
          class Invoice
            def total; end
            def self.build; end
            def Invoice.create; end
            def obj.special; end
            class << self
              def find; end
            end
            define_method(:dynamic) { }
            define_method("named") do end
          end
          module Payable
            extend ActiveSupport::Concern
            included do
              def paid?; end
            end
            class_methods do
              def payable; end
            end
          end
        end
        """
    )
    assert list(functions) == [
        "helper",
        "Billing::Invoice#total",
        "Billing::Invoice.build",
        "Invoice.create",
        "obj.special",
        "Billing::Invoice.find",
        "Billing::Invoice#dynamic",
        "Billing::Invoice#named",
        "Billing::Payable#paid?",
        "Billing::Payable.payable",
    ]


def test_size_of_a_function() -> None:
    parsed = PLUGIN.parse(
        "x.rb",
        b"class A\n  def b\n    # comment\n\n    1\n  end\nend\n",
    )
    [function] = parsed.functions
    assert (function.line, function.end_line, function.code_lines) == (2, 6, 3)


# Each expected value was checked with RuboCop 1.93 (Metrics/CyclomaticComplexity, Ruby 3.4).
@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("1", 1),
        ("a if b", 2),
        ("a unless b", 2),
        ("if a then 1 elsif b then 2 else 3 end", 3),
        ("unless a then 1 else 2 end", 2),
        ("a ? b : c", 2),
        ("a && b || c", 3),
        ("a and b or c", 3),
        ("a ||= 1\n b &&= 2\n c += 1", 3),
        ("while a do end\n until b do end\n for i in c do end", 4),
        ("a while b", 2),
        ("begin; a; end while b", 1),
        ("case a\n when 1, 2 then 3\n when 4 then 5\n else 6\n end", 3),
        ("case a\n in [1] then 2\n in Integer then 3\n end", 3),
        ("a\n rescue A\n 1\n rescue B\n 2", 2),
        ("a rescue nil", 2),
        ("x&.y", 2),
        ("x = 1\n x&.a\n x&.b", 2),
        ("x = 1\n x&.a\n x = 2\n x&.b", 3),
        ("foo&.a\n foo&.b", 3),
        ("list.each { |x| x }", 2),
        ("list.map(&:id)", 2),
        ("list.map { _1 }", 1),
        ("list.map { it }", 1),
        ("list.tap { |x| x }", 1),
        ("-> { a || b }", 2),
        ("list.each do |x|\n x if x\n end", 3),
    ],
)
def test_complexity_as_rubocop(body: str, expected: int) -> None:
    source = "def m(x)\n" + "\n".join(f"  {line.strip()}" for line in body.split("\n")) + "\nend\n"
    assert complexities(source)["m"] == expected


def test_default_values_and_class_bodies_are_not_counted() -> None:
    assert complexities(
        """\
        class A
          scope :active, -> { a || b }
          def m(a = b || c) = a
        end
        """
    ) == {"A#m": 1}


def test_nested_define_method_counts_in_both() -> None:
    assert complexities(
        """\
        class A
          def outer
            define_method(:inner) { |q| q if q }
          end
        end
        """
    ) == {"A#outer": 2, "A#inner": 2}


def test_rspec_it_is_a_method_not_a_block_parameter() -> None:
    assert complexities(
        """\
        def m(list)
          list.each { it "works" do end }
        end
        """
    ) == {"m": 2}


# ----------------------------------------------------------------------------------- resolution


def gems(*names: str) -> list[Dependency]:
    return [
        Dependency(
            name=n, ecosystem=Ecosystem.RUBYGEMS, scope=DependencyScope.RUNTIME, manifest="Gemfile"
        )
        for n in names
    ]


def build(tmp_path: Path, files: dict[str, str], *declared: str) -> RubyResolver:
    for path, content in files.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(dedent(content), encoding="utf-8")
    parsed = {p: PLUGIN.parse(p, (tmp_path / p).read_bytes()) for p in files if p.endswith(".rb")}
    repository = Repository(root=tmp_path, paths=frozenset(files), readable=frozenset(files))
    return RubyResolver(parsed, gems(*declared), repository)


def require(
    resolver: RubyResolver, importer: str, feature: str, form: str = "require"
) -> Resolution:
    return resolver.resolve(importer, RawImport(module=feature, names=(), line=1, form=form))


def constant(resolver: RubyResolver, importer: str, name: str, *nesting: str) -> Resolution:
    raw = RawImport(module=name, names=(), line=1, form="constant", nesting=nesting)
    return resolver.resolve(importer, raw)


def test_requires(tmp_path: Path) -> None:
    resolver = build(
        tmp_path,
        {
            "lib/tool.rb": "",
            "lib/tool/version.rb": "",
            "gems/other/lib/tool.rb": "",
            "test/test_helper.rb": "",
            "test/tool_test.rb": "",
            "bin/run.rb": "",
        },
        "rails",
        "rack-attack",
        "factory_bot_rails",
        "redis-client",
    )
    assert require(resolver, "bin/run.rb", "tool").targets == ("lib/tool.rb",)
    assert require(resolver, "bin/run.rb", "tool/version.rb").targets == ("lib/tool/version.rb",)
    # The closest load path first.
    other = require(resolver, "gems/other/lib/x.rb", "tool")
    assert other.targets == ("gems/other/lib/tool.rb",)
    assert require(resolver, "test/tool_test.rb", "test_helper").targets == ("test/test_helper.rb",)
    relative = "require_relative"
    assert require(resolver, "bin/run.rb", "../lib/tool", relative).targets == ("lib/tool.rb",)
    assert require(resolver, "bin/run.rb", "missing", relative) == Resolution(
        kind=ImportKind.UNRESOLVED
    )
    stdlib = Resolution(kind=ImportKind.STDLIB)
    assert require(resolver, "bin/run.rb", "json") == stdlib
    assert require(resolver, "bin/run.rb", "net/http") == stdlib
    third = ImportKind.THIRD_PARTY
    assert require(resolver, "bin/run.rb", "rails/all") == Resolution(kind=third, package="rails")
    assert require(resolver, "bin/run.rb", "active_record") == Resolution(
        kind=third, package="rails"
    )
    assert require(resolver, "bin/run.rb", "rack/attack") == Resolution(
        kind=third, package="rack-attack"
    )
    assert require(resolver, "bin/run.rb", "factory_bot") == Resolution(
        kind=third, package="factory_bot_rails"
    )
    assert require(resolver, "bin/run.rb", "redis_client") == Resolution(
        kind=third, package="redis-client"
    )
    assert constant(resolver, "bin/run.rb", "RedisClient::Error") == Resolution(
        kind=third, package="redis-client"
    )
    assert require(resolver, "bin/run.rb", "nope") == Resolution(kind=ImportKind.UNRESOLVED)


RAILS_APP = {
    "config/application.rb": """\
        module Shop
          class Application < Rails::Application
            config.autoload_lib(ignore: %w[assets tasks])
            config.autoload_paths << "#{root}/extras"
            config.eager_load_paths += [Rails.root.join("services", "v2")]
          end
        end
        """,
    "app/models/user.rb": "class User < ApplicationRecord\n  MAX = 3\nend\n",
    "app/models/application_record.rb": "class ApplicationRecord < ActiveRecord::Base; end\n",
    "app/models/admin/user.rb": "class Admin::User; end\n",
    "app/models/concerns/trackable.rb": "module Trackable; end\n",
    "app/controllers/admin/users_controller.rb": "",
    "app/lib/activitypub/tag_manager.rb": "",
    "lib/shop/money.rb": "",
    "lib/tasks/seed.rb": "",
    "extras/helper.rb": "",
    "services/v2/pay.rb": "",
}


def test_zeitwerk_roots_and_lexical_lookup(tmp_path: Path) -> None:
    resolver = build(tmp_path, RAILS_APP, "rails")
    controller = "app/controllers/admin/users_controller.rb"
    inside = ("Admin::UsersController", "Admin")
    # ``User`` inside ``module Admin`` is ``Admin::User``; at the top level, ``User``.
    assert constant(resolver, controller, "User", *inside).targets == ("app/models/admin/user.rb",)
    assert constant(resolver, controller, "User").targets == ("app/models/user.rb",)
    assert constant(resolver, controller, "::User", *inside).targets == ("app/models/user.rb",)
    # A concern folder is a root of its own; a constant inside a class lives in its file.
    assert constant(resolver, controller, "Trackable").targets == (
        "app/models/concerns/trackable.rb",
    )
    assert constant(resolver, controller, "User::MAX").targets == ("app/models/user.rb",)
    # Inflections do not matter: ``ActivityPub`` is in ``activitypub/``.
    assert constant(resolver, controller, "ActivityPub::TagManager").targets == (
        "app/lib/activitypub/tag_manager.rb",
    )
    # A folder without a file is a namespace: neither an edge nor external.
    assert constant(resolver, controller, "Admin") == Resolution()
    assert constant(resolver, controller, "Shop::Money").targets == ("lib/shop/money.rb",)
    assert constant(resolver, controller, "Helper").targets == ("extras/helper.rb",)
    assert constant(resolver, controller, "Pay").targets == ("services/v2/pay.rb",)
    # ``lib/tasks`` is ignored by ``autoload_lib``.
    assert constant(resolver, controller, "Tasks::Seed") == Resolution(kind=ImportKind.UNRESOLVED)
    third = ImportKind.THIRD_PARTY
    assert constant(resolver, controller, "ActiveRecord::Base") == Resolution(
        kind=third, package="rails"
    )
    assert constant(resolver, controller, "Rails::Application") == Resolution(
        kind=third, package="rails"
    )
    assert constant(resolver, controller, "JSON") == Resolution(kind=ImportKind.STDLIB)
    assert constant(resolver, controller, "StandardError", *inside) == Resolution(
        kind=ImportKind.STDLIB
    )
    assert constant(resolver, controller, "Stripe") == Resolution(kind=ImportKind.UNRESOLVED)


def test_no_autoload_without_rails(tmp_path: Path) -> None:
    resolver = build(tmp_path, {"app/models/user.rb": "", "main.rb": ""})
    assert constant(resolver, "main.rb", "User") == Resolution(kind=ImportKind.UNRESOLVED)


def test_gems_with_require_and_with_zeitwerk(tmp_path: Path) -> None:
    resolver = build(
        tmp_path,
        {
            # A gem that uses ``require``: constants are found where they are defined.
            "lib/queue.rb": "module Queue\n  class Error < StandardError; end\nend\n",
            "lib/queue/client.rb": "module Queue\n  class Client; end\nend\n",
            "lib/queue/server.rb": "module Queue\n  class Server; end\nend\n",
            "lib/fakequeue.rb": "module Queue; end\n",
            # A gem that uses Zeitwerk.
            "gem/lib/tidy.rb": "loader = Zeitwerk::Loader.for_gem\nmodule Tidy; end\n",
            "gem/lib/tidy/formatter.rb": "",
        },
    )
    assert constant(
        resolver, "lib/queue/server.rb", "Client", "Queue::Server", "Queue"
    ).targets == ("lib/queue/client.rb",)
    # A namespace reopened in many files is the file named after it.
    assert constant(resolver, "lib/queue/server.rb", "Queue").targets == ("lib/queue.rb",)
    assert constant(resolver, "lib/queue/server.rb", "Queue::Error").targets == ("lib/queue.rb",)
    assert constant(resolver, "gem/lib/tidy.rb", "Tidy::Formatter").targets == (
        "gem/lib/tidy/formatter.rb",
    )


def test_analyze_code_links_ruby_files(tmp_path: Path) -> None:
    sources = {
        "config/application.rb": "require_relative 'boot'\nrequire 'rails/all'\n",
        "config/boot.rb": "require 'bundler/setup'\n",
        "app/models/user.rb": (
            "class User < ApplicationRecord\n"
            "  def admin?\n    role == 'admin' || owner?\n  end\nend\n"
        ),
        "app/models/application_record.rb": "class ApplicationRecord < ActiveRecord::Base\nend\n",
    }
    files = []
    for path, content in sources.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(content, encoding="utf-8")
        files.append(
            FileEntry(path=path, size_bytes=len(content), status=FileStatus.OK, language="Ruby")
        )

    entries, graph, _tokens = analyze_code(tmp_path, files, gems("rails"))

    assert [(e.source, e.target) for e in graph.edges] == [
        ("app/models/user.rb", "app/models/application_record.rb"),
        ("config/application.rb", "config/boot.rb"),
    ]
    assert [(e.path, e.module, e.kind, e.package) for e in graph.external] == [
        ("app/models/application_record.rb", "ActiveRecord::Base", ImportKind.THIRD_PARTY, "rails"),
        ("config/application.rb", "rails/all", ImportKind.THIRD_PARTY, "rails"),
        ("config/boot.rb", "bundler/setup", ImportKind.STDLIB, None),
    ]
    functions = {
        e.path: [(f.name, f.complexity) for f in e.functions] for e in entries if e.functions
    }
    assert functions == {"app/models/user.rb": [("User#admin?", 2)]}
