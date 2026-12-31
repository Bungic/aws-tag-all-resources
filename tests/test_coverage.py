"""What gets the tag and what does not. Fake boto3, no AWS access.

The module exits on import while the tag is a placeholder, so the test loads
the source with test values in place.
"""
import pathlib
import types

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "tagAllResources.py"

TAGGED_ONCE = "arn:aws:sqs:us-east-1:111111111111:had-a-tag"
NEVER_TAGGED_ACL = "arn:aws:wafv2:us-east-1:111111111111:regional/webacl/a/1"


def load():
    source = SOURCE.read_text()
    source = source.replace('"REPLACE_WITH_YOUR_TAG_KEY"', '"team"')
    source = source.replace('"REPLACE_WITH_YOUR_TAG_VALUE"', '"x"')
    module = types.ModuleType("tagger_under_test")
    exec(compile(source, str(SOURCE), "exec"), module.__dict__)
    return module


class FakeAws:
    def __init__(self):
        self.services = set()
        self.tagged = []

    def client(self, service, **_):
        fake = self
        fake.services.add(service)

        class Pages:
            def __init__(self, name):
                self.name = name

            def paginate(self, **_):
                if self.name == "get_resources":
                    return [{"ResourceTagMappingList": [{"ResourceARN": TAGGED_ONCE, "Tags": []}]}]
                return [{}]

        class Client:
            def get_paginator(self, name):
                return Pages(name)

            def list_web_acls(self, Scope, **_):
                return {"WebACLs": [{"ARN": NEVER_TAGGED_ACL}] if Scope == "REGIONAL" else []}

            def list_ip_sets(self, **_):
                return {}

            list_rule_groups = list_regex_pattern_sets = list_ip_sets

            def list_tags_for_resource(self, **_):
                return {"TagInfoForResource": {"TagList": []}}

            def tag_resources(self, ResourceARNList, Tags):
                fake.tagged.extend(ResourceARNList)
                return {}

        return Client()


def test_coverage(monkeypatch):
    tagger, fake = load(), FakeAws()
    monkeypatch.setattr(tagger.boto3, "client", fake.client)
    monkeypatch.setattr(tagger.time, "sleep", lambda _s: None)

    tagger.process_region("us-east-1")

    assert sorted(fake.tagged) == sorted([TAGGED_ONCE, NEVER_TAGGED_ACL])
    # Only these services are listed natively. A never-tagged resource anywhere
    # else (an SQS queue, say) is not asked for, so it is never seen.
    assert fake.services == {
        "resourcegroupstaggingapi", "wafv2", "cloudfront", "route53", "globalaccelerator",
    }
