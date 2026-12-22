# Product

<!-- impeccable:product-schema 1 -->

## Platform

Terminale (TUI Textual).

## Users

Chi gestisce workspace remoti via SSH e desidera cercare un progetto e aprire o riprendere rapidamente una shell o OpenCode.

## Product Purpose

SWM — SSH Workspace Manager — seleziona directory remote e avvia o ripristina workspace persistenti su tmux remoto. Il flusso principale è la ricerca di un progetto seguita dall'apertura o dalla ripresa di una sessione; l'ispezione dei dettagli è occasionale.

## Operating Context

La TUI viene usata in un terminale a schermo intero, con interazione prevalentemente da tastiera. Il server remoto espone directory configurate ed esegue SSH e tmux; OpenCode è opzionale.

## Capabilities and Constraints

- Directory e sessioni sono recuperate indipendentemente; le sessioni shell e OpenCode sono distinte e possono essere collegate o scollegate.
- La selezione di una sessione esistente consente di riprenderla anche se la relativa directory non compare più nella discovery.
- L'apertura di un workspace supporta un numero positivo di terminali senza limite fissato da SWM; la TUI offre un campo numerico con valore iniziale 2. Il numero massimo di righe per colonna è configurabile; le colonne hanno larghezza uniforme e occupano tutta l'altezza.
- L'interfaccia deve lasciare la gestione delle sessioni e la logica di collegamento ai componenti applicativi condivisi con la CLI.

## Brand Commitments

Il nome è SWM — SSH Workspace Manager.

## Product Principles

- Privilegiare ricerca, apertura e ripristino rispetto ai dettagli di ispezione.
- Mantenere visibili e comprensibili le sessioni e il loro stato.
- Preservare un flusso veloce e interamente utilizzabile da tastiera.
- Non creare o alterare sessioni involontariamente quando si sceglie un'azione.
