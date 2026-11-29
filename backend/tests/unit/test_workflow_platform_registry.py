import unittest

from workflow_platform.registry import (
    DuplicateWorkflowError,
    WorkflowNotFoundError,
    WorkflowRegistry,
)


class ExampleWorkflow:
    workflow_id = "account-opening"
    version = "1.0.0"
    state_schema = dict

    def build(self, dependencies):
        return {"dependencies": dependencies}


class WorkflowRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = WorkflowRegistry()
        self.definition = ExampleWorkflow()

    def test_register_and_resolve_exact_definition(self):
        self.registry.register(self.definition)

        resolved = self.registry.get("account-opening", "1.0.0")

        self.assertIs(resolved, self.definition)
        self.assertTrue(self.registry.contains("account-opening", "1.0.0"))
        self.assertEqual(len(self.registry), 1)

    def test_rejects_duplicate_workflow_id_and_version(self):
        self.registry.register(self.definition)

        with self.assertRaises(DuplicateWorkflowError):
            self.registry.register(ExampleWorkflow())

    def test_allows_multiple_versions_of_same_workflow(self):
        self.registry.register(self.definition)

        version_two = ExampleWorkflow()
        version_two.version = "2.0.0"
        self.registry.register(version_two)

        self.assertIs(self.registry.get("account-opening", "1.0.0"), self.definition)
        self.assertIs(self.registry.get("account-opening", "2.0.0"), version_two)
        self.assertEqual(
            self.registry.versions("account-opening"),
            ("1.0.0", "2.0.0"),
        )

    def test_does_not_fall_back_to_another_version(self):
        self.registry.register(self.definition)

        with self.assertRaises(WorkflowNotFoundError):
            self.registry.get("account-opening", "2.0.0")

    def test_unknown_workflow_raises_typed_error(self):
        with self.assertRaises(WorkflowNotFoundError):
            self.registry.get("lending", "1.0.0")

    def test_rejects_invalid_definition_contract(self):
        invalid_definitions = [
            type("MissingId", (), {
                "workflow_id": "",
                "version": "1.0.0",
                "state_schema": dict,
                "build": lambda self, deps: object(),
            })(),
            type("MissingVersion", (), {
                "workflow_id": "example",
                "version": " ",
                "state_schema": dict,
                "build": lambda self, deps: object(),
            })(),
            type("InvalidSchema", (), {
                "workflow_id": "example",
                "version": "1.0.0",
                "state_schema": {},
                "build": lambda self, deps: object(),
            })(),
            type("MissingBuild", (), {
                "workflow_id": "example",
                "version": "1.0.0",
                "state_schema": dict,
            })(),
        ]

        for definition in invalid_definitions:
            with self.subTest(definition=type(definition).__name__):
                with self.assertRaises(ValueError):
                    self.registry.register(definition)

    def test_versions_for_unknown_workflow_is_empty(self):
        self.assertEqual(self.registry.versions("unknown"), ())


if __name__ == "__main__":
    unittest.main()
