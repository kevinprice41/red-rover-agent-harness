"""Review worker. Executes one pinned step. No AWS identity. No Loom write."""

from __future__ import annotations

import json
from typing import Any

from redrover_harness.audit import emit_audit
from redrover_harness.codemode import CodeMode
from redrover_harness.config import Settings
from redrover_harness.document_context import DocumentContext
from redrover_harness.factory_docs import propose_authored_documents, propose_documents
from redrover_harness.ids import new_id
from redrover_harness.models import ModelError, Models
from redrover_harness.progress import Progress, completion_text
from redrover_harness.registry import Registry
from redrover_harness.scope import gateway_arguments, namespace_of, normalize_scope
from redrover_harness.tools import Tools


class Worker:
    def __init__(
        self,
        settings: Settings,
        registry: Registry,
        tools: Tools,
        models: Models | None = None,
        codemode: CodeMode | None = None,
        progress: Progress | None = None,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.tools = tools
        self.models = models or Models(settings)
        self.codemode = codemode
        self.progress = progress
        if self.codemode is not None:
            self.codemode.progress = progress

    def execute(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        with self.registry.pin(run.get("catalogDigest")):
            return self._execute(step, run, prior)

    def _execute(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        attempt_id = new_id("atm")
        step_type = step["type"]
        if step_type == "tool":
            result = self._tool(step, run, prior)
        elif step_type == "code":
            result = self._code(step, run, prior)
        elif step_type == "agent":
            result = self._agent(step, run, prior)
        elif step_type == "think":
            result = self._think(step, run, prior)
        elif step_type == "condition":
            result = self._condition(step, run, prior)
        elif step_type == "replan":
            result = {"replan": True}
        else:
            raise ValueError(f"unknown step type {step_type}")
        status = "waiting" if result.get("needsInput") else "completed"
        return {"attemptId": attempt_id, "stepId": step["id"], "status": status, "result": result}

    def _tool(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        arguments = dict(run.get("input") or {})
        scope = normalize_scope(run.get("scope") or {"namespace": run.get("namespace") or ""})
        arguments.update(gateway_arguments(scope, arguments))
        arguments["scope"] = scope
        arguments["namespace"] = namespace_of(scope)
        arguments["generation"] = run["generation"]
        arguments["runId"] = run.get("run_id")
        arguments["run_id"] = run.get("run_id")
        if prior.get("load"):
            entity = (prior["load"].get("entity") or {})
            arguments.setdefault("recordId", entity.get("id"))
            arguments.setdefault("entityId", entity.get("id"))
        if prior.get("resolve"):
            entity = prior["resolve"].get("entity") or {}
            arguments.setdefault("sku", entity.get("sku"))
            arguments.setdefault("itemId", entity.get("itemId") or entity.get("offerId"))
        if prior.get("read"):
            entity = prior["read"].get("entity") or {}
            arguments.setdefault("itemId", entity.get("id"))
            arguments.setdefault("entityId", entity.get("id"))
        if step["id"] == "present":
            decide = prior.get("decide") or {}
            arguments.update(decide.get("selection") or {})
        if step["capability"].startswith("get_context") or step["capability"].startswith("get_document"):
            hub_id = arguments.get("hubId") or arguments.get("entityId")
            if not hub_id:
                citations = [item for item in (run.get("citations") or []) if isinstance(item, str)]
                hub_id = citations[0] if citations else ""
            if hub_id:
                arguments.setdefault("hubId", hub_id)
        if (
            step["capability"].startswith("query_stage")
            or step["capability"].startswith("registry.query")
            or step["capability"].startswith("search")
        ):
            arguments.setdefault("scope", scope)
            if run.get("collections"):
                arguments.setdefault("collections", (run.get("collections") or {}).get("read") or [])
            stage = self._workflow_stage(run, scope)
            if stage:
                arguments.setdefault("stage", stage)
        if step["capability"].startswith("search"):
            arguments.setdefault("query", run.get("goal") or "")
        if step["capability"].startswith("web.search"):
            arguments.setdefault("query", run.get("goal") or "")
            arguments.setdefault("objective", run.get("goal") or "")
        if step["capability"].startswith("discovery.interview"):
            answers = self._caller_answers(run, prior)
            if answers:
                arguments.setdefault("answers", answers)
        allowed = self._plan_tools(run)
        if allowed and step["capability"] not in allowed and step["capability"].split("@", 1)[0] not in {item.split("@", 1)[0] for item in allowed}:
            raise RuntimeError(f"{step['capability']} is outside the plan allow-list")
        resolved = self.registry.resolve(step["capability"])
        self._activity(run, step, "tool.started", text=f"Calling {resolved.get('name') or step['capability']}.")
        if resolved.get("kind") == "script":
            if not self.codemode:
                raise RuntimeError("code mode is not configured")
            published = dict(run)
            published["input"] = arguments
            result = self.codemode.run_published(step["capability"], published)
        else:
            result = self.tools.invoke(step["capability"], arguments, run.get("token"))
        emit_audit(
            "tool.call",
            run_id=run.get("run_id"),
            step_id=step.get("id"),
            capability=step.get("capability"),
            namespace=namespace_of(run.get("scope") or {}),
            decision="allow",
        )
        self._activity(run, step, "tool.completed", text=completion_text(step, result if isinstance(result, dict) else {}))
        return result

    def _code(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        if not self.codemode:
            raise RuntimeError("code mode is not configured")
        self._activity(run, step, "script.started", text="Generating and running the script against the pinned libraries.")
        result = self.codemode.run_item(step["capability"], run, prior)
        emit_audit(
            "script.run",
            run_id=run.get("run_id"),
            step_id=step.get("id"),
            capability=step.get("capability"),
            digest=result.get("sourceDigest"),
            decision="allow",
        )
        self._activity(run, step, "script.completed", text=completion_text(step, result))
        return result

    def _agent(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        agent = self.registry.resolve(step["capability"])
        allowed = set(agent.get("tools") or [])
        code_modes = list(agent.get("codeMode") or [])
        skills = self._skill_docs(run, agent)
        writes = bool((agent.get("collections") or {}).get("write") or agent.get("writes"))
        context = None
        if agent.get("documentContext"):
            if "get_document@1" not in allowed or "get_document@1" not in self._plan_tools(run):
                raise RuntimeError("Pinned document read capability is required")
            if "stage" not in prior:
                if "query_stage@1" not in allowed or "query_stage@1" not in self._plan_tools(run):
                    raise RuntimeError("Pinned stage query capability is required")
                args = gateway_arguments(run["scope"])
                args.update(stage=agent["stage"], generation=run["generation"])
                prior = {**prior, "stage": self.tools.invoke("query_stage@1", args, run.get("token"))}
            context = DocumentContext(agent["documentContext"], self.tools, run, prior)
            if not context.select():
                ids = ", ".join(context.required) or "none in this generation"
                return self._waiting(run, step, source="agent", prompt=f"Which requirement IDs should guide this design? Available: {ids}")
        if code_modes and not writes:
            if not self.codemode:
                raise RuntimeError("code mode is not configured")
            generated = self.codemode.run_item(code_modes[0], run, prior)
            return {
                "agent": f"{agent['id']}@{agent['version']}",
                "allowedTools": sorted(allowed),
                "codeMode": generated["codeMode"],
                "sourceDigest": generated["sourceDigest"],
                "result": generated["result"],
                "statement": f"{agent['name']} generated a script for {run['goal']}",
            }
        if not self.settings.bedrock_enabled and agent.get("modelAlias") and not writes:
            raise RuntimeError("bedrock is off; agent steps that require a model are refused")
        if self.models.configured:
            parsed = None
            alias = str(agent.get("modelAlias") or self.settings.litellm_model)
            self._model_started(run, step, alias)
            try:
                prompt = {
                    "agent": agent, "goal": run.get("goal"), "scope": run.get("scope"),
                    "generation": run.get("generation"), "input": run.get("input") or {},
                    "allowedTools": sorted(allowed), "prior": prior, "facts": run.get("facts") or [],
                    "skills": [{"id": skill["id"], "text": skill.get("text")} for skill in skills],
                }

                def complete(user):
                    return self.models.complete_json(
                        alias=alias, system=self._agent_system(agent, skills), user=user,
                        on_thought=lambda delta: self._thought(run, step, delta), reasoning=alias == "reasoning",
                    )

                parsed = context.complete(complete, prompt) if context else complete(json.dumps(prompt, default=str))
            except ModelError:
                if not writes or agent.get("authoredDocuments"):
                    raise
            if parsed is not None:
                self._model_completed(run, step, alias)
                if context and parsed.get("needsInput"):
                    return self._waiting(run, step, source="agent", prompt=parsed.get("prompt") or "Please clarify the design brief.",
                                         questions=parsed.get("questions"))
                if agent.get("authoredDocuments"):
                    if "document.propose@1" not in allowed or "document.propose@1" not in self._plan_tools(run):
                        raise RuntimeError("Pinned document proposal capability is required")
                    expected, written = propose_authored_documents(self.tools, agent, run, parsed.get("documents"))
                    accepted = [item for item in written if item.get("accepted") is True]
                    return {"agent": step["capability"], "expectedWrites": expected, "written": written, "documents": accepted,
                            "sourceCitations": list(context.sources) if context else [], "statement": parsed.get("statement"),
                            "allowedTools": sorted(allowed)}
                requested = self._requested_input(parsed, run, step)
                if requested:
                    return requested
                selection = parsed.get("selection") if isinstance(parsed.get("selection"), dict) else parsed
                result = {
                    "agent": f"{agent['id']}@{agent['version']}",
                    "allowedTools": sorted(allowed),
                    "statement": str(parsed.get("statement") or f"{agent['name']} completed {run['goal']}"),
                    "model": agent.get("modelAlias") or self.settings.litellm_model,
                }
                if parsed.get("documents") is not None:
                    result["documents"] = parsed.get("documents")
                    result["citations"] = parsed.get("citations") or []
                    result["collections"] = agent.get("collections") or {}
                if selection.get("component") or selection.get("entityId"):
                    result["selection"] = {
                        "component": str(selection.get("component") or ""),
                        "version": str(selection.get("version") or "1.0.0"),
                        "entityId": str(selection.get("entityId") or ""),
                        "hubId": selection.get("hubId"),
                    }
                if writes:
                    return self._finish_writes(agent, run, prior, allowed, result)
                return result
        if agent.get("authoredDocuments"):
            raise RuntimeError("A configured model is required to author documents")
        requested = self._local_request(agent, run, prior, skills, step)
        if requested:
            return requested
        self._activity(run, step, "step.progress", text="Considering the goal against the pinned context.")
        if writes:
            return self._finish_writes(agent, run, prior, allowed)
        registry = prior.get("registry") or {}
        kinds = set(((run.get("scope") or {}).get("kinds") or []) or ["component"])
        candidates = [item for item in registry.get("entries") or [] if item.get("kind") in kinds]
        selected = candidates[0] if candidates else {}
        selection = {
            "component": selected.get("harnessId") or selected.get("name") or "",
            "version": "1.0.0",
            "entityId": ((prior.get("read") or prior.get("load") or {}).get("entity") or {}).get("id")
            or (run.get("input") or {}).get("recordId")
            or (run.get("input") or {}).get("draftId")
            or (run.get("input") or {}).get("entityId")
            or "",
        }
        if selected.get("id"):
            selection["hubId"] = selected.get("id")
        return {
            "agent": f"{agent['id']}@{agent['version']}",
            "allowedTools": sorted(allowed),
            "selection": {key: selection[key] for key in ("component", "version", "entityId")},
            "statement": f"{agent['name']} completed {run['goal']}",
        }

    def _finish_writes(
        self,
        agent: dict[str, Any],
        run: dict[str, Any],
        prior: dict[str, Any],
        allowed: set[str],
        result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        documents = list((result or {}).get("documents") or [])
        if not documents:
            for value in prior.values():
                if isinstance(value, dict) and value.get("documents"):
                    documents.extend(value.get("documents") or [])
        answers = self._caller_answers(run, prior)
        if answers and prior.get("interview") is not None:
            prior = dict(prior)
            prior["interview"] = {**(prior.get("interview") or {}), "answers": answers}
        expected: list[dict[str, Any]] = []
        written: list[dict[str, Any]] = []
        if "document.propose@1" in allowed:
            if "document.propose@1" not in self._plan_tools(run):
                raise RuntimeError("Pinned document proposal capability is required")
            expected, written = propose_documents(self.tools, agent, run, answers)
            documents.extend(item for item in written if item.get("accepted") is True)
        citations = [item.get("id") for item in documents if isinstance(item, dict) and item.get("id")]
        finished = {
            "agent": f"{agent['id']}@{agent['version']}",
            "allowedTools": sorted(allowed),
            "scope": run.get("scope") or {},
            "collections": agent.get("collections") or {},
            "documents": documents,
            "citations": citations,
            "expectedWrites": expected,
            "written": written,
            "answers": answers or {},
            "statement": (result or {}).get("statement") or f"{agent['name']} completed {run['goal']}",
        }
        if result and result.get("model"):
            finished["model"] = result["model"]
        return finished

    def _think(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        if not self.settings.bedrock_enabled:
            raise RuntimeError("bedrock is off; think steps are refused")
        skills = self._skill_docs(run)
        if self.models.configured:
            self._model_started(run, step, self.settings.litellm_model)
            parsed = self.models.complete_json(
                alias=self.settings.litellm_model,
                system=self._agent_system({"name": "planner"}, skills),
                user=json.dumps(
                    {
                        "goal": run.get("goal"),
                        "step": step,
                        "prior": prior,
                        "input": run.get("input") or {},
                        "facts": run.get("facts") or [],
                    },
                    default=str,
                ),
                on_thought=lambda delta: self._thought(run, step, delta),
                reasoning=self.settings.litellm_model == "reasoning",
            )
            self._model_completed(run, step, self.settings.litellm_model)
            requested = self._requested_input(parsed, run, step)
            if requested:
                return requested
            thought = parsed.get("thought") or parsed.get("statement") or run["goal"]
            if thought:
                self._thought(run, step, str(thought))
            return {"thought": thought, "prior": list(prior), "model": self.settings.litellm_model}
        self._activity(run, step, "step.progress", text="Considering the goal against the evidence so far.")
        return {"thought": run["goal"], "prior": list(prior)}

    def _condition(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        if step.get("gate") and not self._gate_answered(run, str(step.get("id") or "")):
            return self._waiting(
                run,
                step,
                source="workflow",
                prompt=str(step.get("prompt") or "This workflow needs input from the caller before it can continue."),
                gate=str(step.get("id") or ""),
            )
        predicate = str(step.get("predicate") or "true")
        return {"predicate": predicate, "branch": self._predicate_holds(predicate, prior), "prior": list(prior)}

    def _predicate_holds(self, predicate: str, prior: dict[str, Any]) -> bool:
        text = predicate.strip()
        if text in {"", "true", "True"}:
            return True
        if text in {"false", "False"}:
            return False
        if text.startswith("outcome="):
            expected = text.split("=", 1)[1]
            for result in reversed(list(prior.values())):
                if isinstance(result, dict) and result.get("outcome"):
                    return str(result.get("outcome")) == expected
            return False
        if text.startswith("passed="):
            expected = text.split("=", 1)[1].lower() == "true"
            for result in reversed(list(prior.values())):
                if isinstance(result, dict) and "passed" in result:
                    return bool(result.get("passed")) is expected
            return False
        return True

    def _plan_tools(self, run: dict[str, Any]) -> set[str]:
        tools = run.get("planTools") or run.get("tools") or []
        return {str(item) for item in tools}

    def _workflow_stage(self, run: dict[str, Any], scope: dict[str, Any]) -> str:
        tagged = (scope.get("tags") or {}).get("stage")
        if tagged:
            return str(tagged)
        ref = str(run.get("workflow") or "")
        if "@" not in ref:
            return ""
        try:
            workflow = self.registry.resolve(ref)
        except Exception:
            return ""
        return str(workflow.get("stage") or "")

    def _skill_docs(self, run: dict[str, Any], agent: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        refs = list(run.get("skills") or [])
        if agent:
            refs.extend(agent.get("skills") or [])
        docs: list[dict[str, Any]] = []
        seen: set[str] = set()
        for ref in ["ask-user@1", *refs]:
            try:
                skill = self.registry.resolve(ref if "@" in str(ref) else f"{ref}@1")
            except Exception:
                continue
            key = f"{skill['id']}@{skill['version']}"
            if key in seen or skill.get("kind") != "skill":
                continue
            seen.add(key)
            docs.append(skill)
        return docs

    def _agent_system(self, agent: dict[str, Any], skills: list[dict[str, Any]]) -> str:
        skill_text = "\n".join(f"{skill['id']}: {skill.get('text') or ''}" for skill in skills)
        return (
            "You are a Red Rover harness agent. Return only JSON that matches the output schema. "
            "If required information is missing, return {\"needsInput\": true, \"questions\": [{\"id\": \"answer\", \"prompt\": \"...\"}]}. "
            "Do not invent missing facts. Select a component, version, and entityId when the schema asks for a selection. "
            "Do not invent product props.\n"
            f"Agent: {agent.get('name') or 'agent'}\n"
            f"Skills:\n{skill_text}"
        )

    def _requested_input(self, parsed: dict[str, Any], run: dict[str, Any], step: dict[str, Any]) -> dict[str, Any] | None:
        if not parsed.get("needsInput"):
            return None
        if self._caller_answers(run, {}):
            return None
        questions = parsed.get("questions") if isinstance(parsed.get("questions"), list) else []
        prompt = str(
            parsed.get("prompt")
            or parsed.get("statement")
            or _question_prompt(questions)
            or "This run needs information from the caller."
        )
        return self._waiting(run, step, source="agent", prompt=prompt, questions=questions)

    def _local_request(
        self,
        agent: dict[str, Any],
        run: dict[str, Any],
        prior: dict[str, Any],
        skills: list[dict[str, Any]],
        step: dict[str, Any],
    ) -> dict[str, Any] | None:
        if self._caller_answers(run, prior):
            return None
        if not self._missing_caller_information(agent, prior, skills):
            return None
        return self._waiting(
            run,
            step,
            source="agent",
            prompt=f"This run needs information from the caller to continue: {run.get('goal')}",
        )

    def _missing_caller_information(
        self,
        agent: dict[str, Any],
        prior: dict[str, Any],
        skills: list[dict[str, Any]],
    ) -> bool:
        skill_ids = {str(skill.get("id") or "") for skill in skills}
        if "ask-user" not in skill_ids:
            return False
        for value in prior.values():
            if isinstance(value, dict) and "answers" in value and not value.get("answers"):
                return True
        for tool_ref in agent.get("tools") or []:
            try:
                tool = self.registry.resolve(str(tool_ref) if "@" in str(tool_ref) else f"{tool_ref}@1")
            except Exception:
                continue
            if tool.get("collectsCallerInput"):
                return True
        return False

    def _caller_answers(self, run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any] | None:
        payload = run.get("input") or {}
        answers = payload.get("answers")
        if isinstance(answers, dict) and answers:
            return answers
        if payload.get("answer"):
            return {"answer": payload.get("answer")}
        for value in prior.values():
            if not isinstance(value, dict):
                continue
            prior_answers = value.get("answers")
            if isinstance(prior_answers, dict) and prior_answers:
                return prior_answers
        for fact in run.get("facts") or []:
            if fact.get("source") == "caller-input" and fact.get("statement"):
                return {"answer": fact.get("statement")}
        return None

    def _gate_answered(self, run: dict[str, Any], gate_id: str) -> bool:
        gates = (run.get("input") or {}).get("gates") or {}
        return bool(gate_id and gates.get(gate_id))

    def _waiting(
        self,
        run: dict[str, Any],
        step: dict[str, Any],
        *,
        source: str,
        prompt: str,
        questions: list[Any] | None = None,
        gate: str | None = None,
    ) -> dict[str, Any]:
        items = questions or [{"id": "answer", "prompt": prompt}]
        asked = _question_prompt(items)
        if asked:
            prompt = asked
        return {
            "needsInput": True,
            "source": source,
            "stepId": step.get("id"),
            "prompt": prompt,
            "questions": items,
            "gate": gate,
            "goal": run.get("goal"),
        }

    def _activity(self, run: dict[str, Any], step: dict[str, Any], event_type: str, *, text: str, thought: str | None = None) -> None:
        if not self.progress:
            return
        self.progress.emit(
            run,
            event_type,
            stepId=step.get("id"),
            stepType=step.get("type"),
            capability=step.get("capability"),
            text=text,
            thought=thought,
        )

    def _thought(self, run: dict[str, Any], step: dict[str, Any], delta: str) -> None:
        self._activity(run, step, "model.thought", text="Thinking through this step.", thought=delta)

    def _model_started(self, run: dict[str, Any], step: dict[str, Any], alias: str) -> None:
        self._activity(run, step, "model.started", text=f"Asking the {alias} model to work through this step.")

    def _model_completed(self, run: dict[str, Any], step: dict[str, Any], alias: str) -> None:
        self._activity(run, step, "model.completed", text=f"The {alias} model finished this step.")


def _question_prompt(questions: list[Any] | None) -> str:
    texts: list[str] = []
    for item in questions or []:
        if isinstance(item, dict):
            text = str(item.get("prompt") or item.get("question") or "").strip()
        else:
            text = str(item).strip()
        if text:
            texts.append(text)
    return "\n\n".join(texts)
