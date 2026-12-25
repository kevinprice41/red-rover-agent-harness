# Ontology reads and writes

A discovery, design, or architecture run treats the ontology as the vocabulary it may use. The foundation ontology is the platform contract for the pinned factory release. Product objects extend that contract as the SDLC proceeds. The run reads the composed ontology, then proposes additive objects. It does not modify foundation files.

![Agents read and extend the ontology](visuals/ontology-sdlc.svg)

The lake contract is the document hub ontology page. The gateway payload is the graph `get_ontology` tool. This page is the harness path.

## 1. Skills and tools

| Item | Role |
| --- | --- |
| `understand-ontology` | Read the composed ontology before writing documents |
| `understand-world` | Read client, industry, policy, organization, user, role, and permission documents |
| `write-world` | Write client, industry, policy, organization, user, role, and permission documents during discovery |
| `extend-ontology` | Propose additive product objects for the current stage |
| `ontology.read` | Calls gateway `get_ontology` for the run namespace |
| `ontology.propose` | Writes a product object through `PUT /v1/ontology` |

Discovery, design, and architecture agents pin both tools. The factory workflows read the ontology at the start of the run.

## 2. Read

`ontology.read` names the run namespace. The worker maps that namespace to `productId` and calls `get_ontology`.

The result includes:

- foundation classes and predicates for the pinned factory release
- `foundationObjectPins`
- `productOntology.objects`
- composed `classes`, `predicates`, and `concepts`
- `cites` on product classes and predicates
- `immutable: ["foundation"]`

Example product-a read, shortened:

```json
{
  "productOntology": {
    "objects": {
      "concepts": { "RecordOwner": 1 },
      "classes": { "OwnedRequirement": 1 },
      "predicates": { "ownedBy": 1 },
      "shapes": {}
    }
  },
  "concepts": [
    { "name": "RecordOwner", "layer": "product", "ontologyVersion": 1 }
  ],
  "predicates": [
    {
      "name": "ownedBy",
      "layer": "product",
      "domain": ["Requirement"],
      "range": ["RecordOwner"],
      "ontologyVersion": 1,
      "cites": {
        "domain": [{ "id": "Requirement", "ontologyVersion": 1, "layer": "foundation" }],
        "range": [{ "id": "RecordOwner", "ontologyVersion": 1, "layer": "product" }]
      }
    }
  ]
}
```

The run cites the generation and those object versions. It uses only declared predicates. A domain word that does not need a new class or verb stays in prose and in the document `name`.

## 3. Propose

`ontology.propose` sends a product object to the hub. The hub pins missing citation versions, stores a new object version when the body changed, and asks the projector to publish.

Discovery proposes concepts:

```json
{
  "productId": "product-a",
  "object": {
    "id": "RecordOwner",
    "kind": "concept",
    "definition": "The caller who owns a product record",
    "stage": "discovery"
  }
}
```

Design proposes subclasses and experience predicates:

```json
{
  "productId": "product-a",
  "object": {
    "id": "OwnedRequirement",
    "kind": "class",
    "subclassOf": "Requirement",
    "stage": "design"
  }
}
```

Architecture proposes domain predicates and shapes:

```json
{
  "productId": "product-a",
  "object": {
    "id": "ownedBy",
    "kind": "predicate",
    "domain": "Requirement",
    "range": "RecordOwner",
    "stage": "architecture"
  }
}
```

The hub turns `subclassOf: Requirement` into `Requirement@1` when that is the current foundation pin. The agent may also send an explicit citation. The object version that is stored keeps that pin.

A later `RecordOwner` write can advance that concept to version 2. `ownedBy@1` still cites `RecordOwner@1` until `ownedBy` is proposed again.

## 4. What the run refuses

| Proposal | Result |
| --- | --- |
| `documentation/foundation/2026.12/ontology/types.yaml` | Refused. Foundation ontology is immutable |
| An object named `Requirement` or `specifies` | Refused. Foundation names stay closed |
| A class with no known parent | Refused |
| A predicate with an unknown end | Refused |

After a successful proposal the run reads the ontology again, then writes documents with the merged verbs. `document.propose` still writes Markdown. The projector accepts a new verb only after that verb is on the product object pins.

## 5. Stage use

| Stage | Read | Typical proposal |
| --- | --- | --- |
| Discovery | Foundation contract, world documents, and current product concepts | A concept the interviews named |
| Design | World policies, concepts, and classes already pinned | A subclass or an experience predicate |
| Architecture | The merged set, world policies, and product predicates | A domain predicate or a product shape |

The same object model is on every stage. The stage changes which additive terms are appropriate. It does not change the version grain. The grain is the ontology object.
