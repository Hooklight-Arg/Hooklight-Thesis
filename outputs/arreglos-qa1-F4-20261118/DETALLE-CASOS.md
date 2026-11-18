# Casos originales del QA1, uno por uno

Cada ID se conserva de resultados.csv y clasificacion-fallas.csv. El estado proviene de la evidencia, no de la clasificación histórica.

## D13-PY-6fffbaf88a45e9 — PASS

`tests.test_academy::test_personal_path_prioritizes_verify_signals_without_exposing_answers`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Empate de señales: prioridad por puntaje y slug en academy_personalization; conserva ambas recomendaciones, prioridad alta y privacidad de respuestas.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-08ad10b6ac03c1 — PASS

`tests.test_api::test_intake_accepts_shared_mailboxes_without_individual_participants`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-b0ced40a03ab90 — PASS

`tests.test_api::test_intake_rejects_duplicate_with_both_recipient_positions`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-d7986acf02da94 — PASS

`tests.test_api::test_intake_rejects_external_address_when_only_corporate_domain_is_selected`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-7253c1edf9737a — PASS

`tests.test_api::test_intake_mixed_origin_requires_corporate_and_external_addresses`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-9df9bc95feff44 — PASS

`tests.test_api::test_intake_accepts_corporate_and_external_addresses_together`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-fe785acc74ddaf — PASS

`tests.test_api::test_intake_submission_receives_pending_request_and_returns_receipt`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-d28086735b42fd — PASS

`tests.test_authority_notifications::test_switches_fail_closed_before_database[HOOKLIGHT_MODE-local_live_test]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El transporte persistido es el contrato vigente, no HOOKLIGHT_MODE heredado. Se prueba transporte disabled además de mailgun/producción; mailpit con modo heredado mantiene el contrato canónico, sin enviar.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-221278732abe95 — PASS

`tests.test_campaign_execution::test_execution_cannot_cross_local_transport_boundary[changes1]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El transporte persistido es el contrato vigente, no HOOKLIGHT_MODE heredado. Se prueba transporte disabled además de mailgun/producción; mailpit con modo heredado mantiene el contrato canónico, sin enviar.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-3f4cda602549a9 — PASS

`tests.test_campaign_policy_v2::test_weekly_goal_daily_cap_distinct_times_and_messages`

Clasificación: bug real → bug real. confirmado por la regresión.

Bug de producto: el flujo máximo solo limitaba el máximo semanal. Primera fase llena mínimos factibles y la segunda admite capacidad restante; conserva feriados, historia, tope diario y todos los correos. Se agregaron seis regresiones.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-fdccdd047ce920 — PASS

`tests.test_canonical_reads::test_global_is_null_tenant_explicit_signed_authority`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-526087a55da62d — PASS

`tests.test_canonical_reads::test_nonadmin_cannot_receive_global_token[campaign_manager]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-dbc15f7c1dd470 — PASS

`tests.test_canonical_reads::test_nonadmin_cannot_receive_global_token[approver]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-78a873ab7835d2 — PASS

`tests.test_canonical_reads::test_nonadmin_cannot_receive_global_token[analyst]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-cffef46a5d3c6f — PASS

`tests.test_canonical_reads::test_nonadmin_cannot_receive_global_token[member]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-79fad490c7431b — PASS

`tests.test_canonical_reads::test_nonadmin_cannot_receive_global_token[partner_admin]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-df4c92a96f916f — PASS

`tests.test_canonical_reads::test_nonadmin_cannot_receive_global_token[partner_manager]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-4bdef8b5facb00 — PASS

`tests.test_canonical_reads::test_nonadmin_cannot_receive_global_token[partner_analyst]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-d2cb36dff4e8af — PASS

`tests.test_canonical_reads::test_global_token_cannot_authorize_existing_write_or_generation`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-2daae09cb5ed99 — PASS

`tests.test_canonical_reads::test_read_failure_is_503_never_empty_success`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-27d73f334074aa — PASS

`tests.test_canonical_reads::test_invalid_read_filters_are_422[limit=0]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-300532141984dd — PASS

`tests.test_canonical_reads::test_invalid_read_filters_are_422[limit=101]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-8e9664abd63e3b — PASS

`tests.test_canonical_reads::test_invalid_read_filters_are_422[scope=unknown]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-9515f2dfc92c1b — PASS

`tests.test_canonical_reads::test_invalid_read_filters_are_422[classification=unknown]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-74beb0b1469a52 — PASS

`tests.test_canonical_reads::test_invalid_read_filters_are_422[organization_id=bad]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-f8aa58e5c9c61b — PASS

`tests.test_canonical_reads::test_technical_token_cannot_enter_global`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-6adc916dab8b77 — PASS

`tests.test_canonical_reads::test_scoped_technical_admin_cannot_acquire_global_user_authority`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-66367fcc4ab459 — PASS

`tests.test_client_report::test_reaction_enforces_five_clickers_even_if_an_inconsistent_status_says_available[0]`

Clasificación: bug real → test desactualizado. confirmado por la regresión.

El guard n<5 ya devuelve None/insufficient_sample. El producto explica Muestra insuficiente sin cifras: se comprueba el texto exacto y ausencia de valores/cabeceras numéricas en esa sección, aun con status available inconsistente.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-3d494f7c84315e — PASS

`tests.test_client_report::test_reaction_enforces_five_clickers_even_if_an_inconsistent_status_says_available[1]`

Clasificación: bug real → test desactualizado. confirmado por la regresión.

El guard n<5 ya devuelve None/insufficient_sample. El producto explica Muestra insuficiente sin cifras: se comprueba el texto exacto y ausencia de valores/cabeceras numéricas en esa sección, aun con status available inconsistente.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-2dcaa3b28a62b8 — PASS

`tests.test_client_report::test_reaction_enforces_five_clickers_even_if_an_inconsistent_status_says_available[4]`

Clasificación: bug real → test desactualizado. confirmado por la regresión.

El guard n<5 ya devuelve None/insufficient_sample. El producto explica Muestra insuficiente sin cifras: se comprueba el texto exacto y ausencia de valores/cabeceras numéricas en esa sección, aun con status available inconsistente.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-e2c76bd302e60d — PASS

`tests.test_client_report::test_pdf_keeps_client_sections_and_omits_technical_annexes`

Clasificación: dependencia del entorno → dependencia del entorno. confirmado por la regresión.

pypdf es dependencia dev explícita. El selector de oferta comprueba una única sección por token de clase; permite padding adicional sin perder productos, contactos o controles de maquetación.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-381328f2e03d41 — PASS

`tests.test_client_report::test_documented_case_has_one_assurance_by_the_email_without_exporting_annex_evidence`

Clasificación: dependencia del entorno → dependencia del entorno. confirmado por la regresión.

pypdf es dependencia dev explícita. El selector de oferta comprueba una única sección por token de clase; permite padding adicional sin perder productos, contactos o controles de maquetación.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-85d26e208111dc — PASS

`tests.test_client_report::test_cover_summary_navigation_and_contacts_in_real_pdf`

Clasificación: dependencia del entorno → dependencia del entorno. confirmado por la regresión.

pypdf es dependencia dev explícita. El selector de oferta comprueba una única sección por token de clase; permite padding adicional sin perder productos, contactos o controles de maquetación.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-4e5c01195fc7ff — PASS

`tests.test_client_report::test_pdf_toc_has_destination_folios_and_the_recommendations_heading_stays_with_its_first_action`

Clasificación: dependencia del entorno → dependencia del entorno. confirmado por la regresión.

pypdf es dependencia dev explícita. El selector de oferta comprueba una única sección por token de clase; permite padding adicional sin perder productos, contactos o controles de maquetación.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-29f26b7a6a2e44 — PASS

`tests.test_client_report::test_editorial_pdf_has_legible_body_metadata_and_eight_point_folios`

Clasificación: dependencia del entorno → dependencia del entorno. confirmado por la regresión.

pypdf es dependencia dev explícita. El selector de oferta comprueba una única sección por token de clase; permite padding adicional sin perder productos, contactos o controles de maquetación.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-47246c2512836e — PASS

`tests.test_completion_security::test_quick_demo_never_bypasses_mode_or_transport[local_live_test-mailpit-False]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El transporte persistido es el contrato vigente, no HOOKLIGHT_MODE heredado. Se prueba transporte disabled además de mailgun/producción; mailpit con modo heredado mantiene el contrato canónico, sin enviar.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-f4f77f2fd9dfd6 — PASS

`tests.test_guard::test_guard_extension_scopes_collection_to_one_visible_open_message`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se comprueba el selector vigente bodies, exactamente un mensaje visible y enlaces limitados a ese cuerpo; se mantiene la prohibición de lectura global del hilo.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-9c22e93b3171ad — PASS

`tests.test_intake_usability::test_band_contract_matches_manual_and_workbook[18-25]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-1df36e76fca2a8 — PASS

`tests.test_intake_usability::test_band_contract_matches_manual_and_workbook[26-35]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-ea3e1e2938421e — PASS

`tests.test_intake_usability::test_band_contract_matches_manual_and_workbook[36-45]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-ee0805b37ccd3f — PASS

`tests.test_intake_usability::test_band_contract_matches_manual_and_workbook[46-55]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-97e63ee63e1ef8 — PASS

`tests.test_intake_usability::test_band_contract_matches_manual_and_workbook[56+]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-e3a7e812d21bf7 — PASS

`tests.test_intake_usability::test_api_blocks_case_insensitive_duplicate_without_changing_roster`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-22fb8ef04fb6e0 — PASS

`tests.test_intake_usability::test_api_blocks_shared_duplicate_with_both_positions`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-3ece95c0f2ab5c — PASS

`tests.test_intake_usability::test_start_date_margin_in_argentina[2-True]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-991aa30712c3e3 — PASS

`tests.test_intake_usability::test_start_date_margin_in_argentina[3-True]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-e5ecd97c4db79e — PASS

`tests.test_navigation_auth::test_auto_local_scope_from_real_membership[platform_admin]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-340ba8b73d2166 — PASS

`tests.test_navigation_auth::test_auto_local_scope_from_real_membership[campaign_manager]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-3596a8579bc7ee — PASS

`tests.test_navigation_auth::test_auto_local_scope_from_real_membership[approver]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-7dc1297d992790 — PASS

`tests.test_navigation_auth::test_auto_local_scope_from_real_membership[analyst]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-35950dc7adaf5c — PASS

`tests.test_navigation_auth::test_auto_local_scope_from_real_membership[member]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-969fa3d676e174 — PASS

`tests.test_navigation_auth::test_auto_local_scope_from_real_membership[partner_admin]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-03ad3a6560ea03 — PASS

`tests.test_navigation_auth::test_auto_local_scope_from_real_membership[partner_manager]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-5d7d2474bec5fa — PASS

`tests.test_navigation_auth::test_auto_local_scope_from_real_membership[partner_analyst]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-e90db4f757a518 — PASS

`tests.test_navigation_auth::test_auto_oidc_scope_from_real_membership[platform_admin]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-07e66a83328f3e — PASS

`tests.test_navigation_auth::test_auto_oidc_scope_from_real_membership[campaign_manager]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-2edf4f04d76020 — PASS

`tests.test_navigation_auth::test_auto_oidc_scope_from_real_membership[approver]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-3f2c203ded60a9 — PASS

`tests.test_navigation_auth::test_auto_oidc_scope_from_real_membership[analyst]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-20eca77a93fa6c — PASS

`tests.test_navigation_auth::test_invalid_password_cannot_obtain_auto_authority`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-1c386cbddf8373 — PASS

`tests.test_navigation_auth::test_switching_organization_never_promotes_technical_token`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-7482f62757ea52 — PASS

`tests.test_operator_api::test_operator_static_assets_are_available`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

La navegación actual es sidebar más header-search-host; se verifican sus IDs, etiqueta accesible y disponibilidad de JS/CSS, sin exigir el header-navigation retirado.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-2c4c5ea8318940 — PASS

`tests.test_organization_sites::test_single_site_defaults_every_kind_of_recipient`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-dee37fbbbad16c — PASS

`tests.test_organization_sites::test_legacy_intake_retry_does_not_gain_new_wire_keys`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-79afd286231ab8 — PASS

`tests.test_organization_sites::test_multiple_sites_require_an_explicit_valid_reference`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-ba51acc7dd75d5 — PASS

`tests.test_reaction_metrics::test_grafana_uses_campaign_view_and_keeps_null_values`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se exige JOIN por organización y campaña, columnas métricas directas y sin COALESCE en la proyección final. COALESCE de nombres/límites en CTE no convierte una métrica ausente en cero.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-52bc61a25ad329 — PASS

`tests.test_repository_contracts::test_sql_migrations_have_unique_numeric_prefixes`

Clasificación: bug real → test desactualizado. confirmado por la regresión.

Lista histórica exacta de los seis nombres bajo 063/066/069. No se renombra ninguna migración; cualquier prefijo duplicado nuevo o un tercer archivo bajo esos prefijos hace fallar el test.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-1808dee84ee19b — PASS

`tests.test_repository_contracts::test_gmail_extension_uses_explicit_local_api_oidc_and_minimum_permissions`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Permisos exactos de Guard 0.4.3: incluye únicamente el host de Gmail ya requerido por el content script además de los tres hosts API; identity/storage y ausencia de gmail.readonly siguen exigidos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-1e85decfbb62a8 — PASS

`tests.test_resource_names::test_manual_create_is_rejected_in_production_even_for_an_admin`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-fe31c0e09a4f07 — PASS

`tests.test_resource_names::test_global_read_token_cannot_rename_and_technical_admin_cannot_create`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-669142bfdaa122 — PASS

`tests.test_resource_names::test_manual_create_api_uses_explicit_b03_command`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-7ddba75d9acf14 — PASS

`tests.test_session_lifetime::test_context_switch_preserves_lifetime_policy[user-1200]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se dobla únicamente la escritura de auditoría y se comprueba que recibió la membresía exacta; siguen las aserciones de duración y clase del token.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-75506190ff2748 — PASS

`tests.test_session_lifetime::test_context_switch_preserves_lifetime_policy[technical-300]`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se dobla únicamente la escritura de auditoría y se comprueba que recibió la membresía exacta; siguen las aserciones de duración y clase del token.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PY-5a87200e3dc5ca — PASS

`tests.test_verify::test_only_platform_admin_can_activate_plus`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El endpoint antiguo está retirado: Partner recibe 403 y admin 409 con instrucción exacta de usar Planes y productos. Se exige que nunca llame a update_verify_plan.

Evidencia: `cierre-resultados\pytest.xml`.

## D13-PG-ba51acc7dd75d5 — PASS

`tests.test_reaction_metrics::test_grafana_uses_campaign_view_and_keeps_null_values`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Se exige JOIN por organización y campaña, columnas métricas directas y sin COALESCE en la proyección final. COALESCE de nombres/límites en CTE no convierte una métrica ausente en cero.

Evidencia: `cierre-resultados\sql.xml`.

## D13-NODE-51433e66b4cf61 — PASS

`organization lifecycle audit actions retain the historical action and company`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Etiquetas históricas vigentes distinguen antigua Papelera/baja anterior con icono archive y advertencia; no se inventa una eliminación física. Se exige resaltado de la acción.

Evidencia: `cierre-resultados\node.log`.

## D13-NODE-4bdc053ccac561 — PASS

`activity identifies targets, counts and historical outcomes without inventing delivery`

Clasificación: test desactualizado → bug real. confirmado por la regresión.

Bug real de presentación, descubierto tras actualizar la etiqueta: el parser no resaltaba movida a la antigua Papelera, oculta por la baja anterior ni Campaña eliminada. Se amplía el vocabulario; se conserva la aserción para todas las acciones.

Evidencia: `cierre-resultados\node.log`.

## D13-NODE-b04c39c637fc7e — PASS

`keeps hidden or archived current organization without adding it to filtered count`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El selector actual muestra solo Archivada, sin etiquetas técnicas de clasificación. Se conservan identidad, no duplicación, total filtrado y ausencia de clasificación inferida por nombre.

Evidencia: `cierre-resultados\node.log`.

## D13-NODE-f41890dc863055 — PASS

`does not duplicate current resource or classify by name`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

El selector actual muestra solo Archivada, sin etiquetas técnicas de clasificación. Se conservan identidad, no duplicación, total filtrado y ausencia de clasificación inferida por nombre.

Evidencia: `cierre-resultados\node.log`.

## D13-UI-authorization_renewal_ui — TIMEOUT

`authorization_renewal_ui.cjs`

Clasificación: test desactualizado → dependencia del entorno. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\authorization_renewal_ui\salida.log`.

```text

```

## D13-UI-campaign_automation_ui — FAIL

`campaign_automation_ui.cjs`

Clasificación: dependencia del entorno → dependencia del entorno. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\campaign_automation_ui\salida.log`.

```text
Error: ENOENT: no such file or directory, open 'C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-ui\campaign_automation_ui\integration\ui-fixture.json'
    at async open (node:internal/fs/promises:642:25)
    at async Object.readFile (node:internal/fs/promises:1279:14)
    at async C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\campaign_automation_ui.cjs:6:27 {
  errno: -4058,
  code: 'ENOENT',
  syscall: 'open',
  path: 'C:\\Users\\marti\\Desktop\\UTN\\TESIS\\PHISHING-SIMULATION\\Hooklight-Thesis\\outputs\\arreglos-qa1-F4-20261118\\head-ui\\campaign_automation_ui\\integration\\ui-fixture.json'
}

```

## D13-UI-campaign_create_dialog_ui — PASS

`campaign_create_dialog_ui.cjs`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\campaign_create_dialog_ui\salida.log`.

## D13-UI-campaign_creation_ui — FAIL

`campaign_creation_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\campaign_creation_ui\salida.log`.

```text
locator.click: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for getByRole('button', { name: '+ Nueva campaña', exact: true })[22m

    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\campaign_creation_ui.cjs:67:80 {
  log: [
    "  - waiting for getByRole('button', { name: '+ Nueva campaña', exact: true })"
  ],
  name: 'TimeoutError'
}

```

## D13-UI-campaign_directory_ui — FAIL

`campaign_directory_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\campaign_directory_ui\salida.log`.

```text
page.waitForFunction: Timeout 30000ms exceeded.
    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\campaign_directory_ui.cjs:79:95 {
  log: [],
  name: 'TimeoutError'
}

```

## D13-UI-intake_sites_ui — PASS

`intake_sites_ui.cjs`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\intake_sites_ui\salida.log`.

## D13-UI-intake_usability_ui — PASS

`intake_usability_ui.cjs`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\intake_usability_ui\salida.log`.

## D13-UI-local_authorized_tests_ui — FAIL

`local_authorized_tests_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `ui-ultima\local_authorized_tests_ui\salida.log`.

```text
locator.waitFor: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for getByRole('heading', { name: 'Pruebas autorizadas', exact: true }) to be visible[22m

    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-ui-final\project\hooklight-ai\api\tests\local_authorized_tests_ui.cjs:36:75 {
  log: [
    "  - waiting for getByRole('heading', { name: 'Pruebas autorizadas', exact: true }) to be visible"
  ],
  name: 'TimeoutError'
}

```

## D13-UI-manifest_execution_ui — FAIL

`manifest_execution_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\manifest_execution_ui\salida.log`.

```text
locator.waitFor: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for locator('#schedule-campaign-id option[value="synthetic-campaign"]')[22m

    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\manifest_execution_ui.cjs:66:86 {
  log: [
    `  - waiting for locator('#schedule-campaign-id option[value="synthetic-campaign"]')`
  ],
  name: 'TimeoutError'
}

```

## D13-UI-manifest_schedule_ui — FAIL

`manifest_schedule_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\manifest_schedule_ui\salida.log`.

```text
locator.waitFor: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for locator('#schedule-campaign-id option[value="synthetic-campaign"]')[22m

    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\manifest_schedule_ui.cjs:57:86 {
  log: [
    `  - waiting for locator('#schedule-campaign-id option[value="synthetic-campaign"]')`
  ],
  name: 'TimeoutError'
}

```

## D13-UI-operator_approved_ux_ui — FAIL

`operator_approved_ux_ui.cjs`

Clasificación: test desactualizado → dependencia del entorno. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `ui-ultima\operator_approved_ux_ui\salida.log`.

```text
page.screenshot: Timeout 30000ms exceeded.
Call log:
[2m  - taking page screenshot[22m
[2m  - waiting for fonts to load...[22m
[2m  - fonts loaded[22m

    at shot (C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-ui-final\project\hooklight-ai\api\tests\operator_approved_ux_ui.cjs:59:227)
    at async C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-ui-final\project\hooklight-ai\api\tests\operator_approved_ux_ui.cjs:71:94 {
  log: [
    '  - taking page screenshot',
    '  - waiting for fonts to load...',
    '  - fonts loaded'
  ],
  name: 'TimeoutError'
}

```

## D13-UI-operator_consistency_ui — FAIL

`operator_consistency_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `ui-tema\operator_consistency_ui\salida.log`.

```text
locator.waitFor: Error: strict mode violation: locator('[data-review-type]') resolved to 2 elements:
    1) <button type="button" aria-pressed="false" class="review-toggle" data-review-type="organizations">…</button> aka getByRole('button', { name: 'Organizaciones' })
    2) <button type="button" aria-pressed="false" class="review-toggle" data-review-type="campaigns">…</button> aka getByRole('button', { name: 'Campañas' })

Call log:
[2m  - waiting for locator('[data-review-type]') to be visible[22m

    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-ui-ajuste\project\hooklight-ai\api\tests\operator_consistency_ui.cjs:56:44 {
  log: [ "  - waiting for locator('[data-review-type]') to be visible" ]
}

```

## D13-UI-operator_login_ui — PASS

`operator_login_ui.cjs`

Clasificación: test desactualizado → test desactualizado. confirmado por la regresión.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\operator_login_ui\salida.log`.

## D13-UI-operator_pending_ui — FAIL

`operator_pending_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `ui-tema\operator_pending_ui\salida.log`.

```text
locator.waitFor: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for locator('[data-settings]') to be visible[22m

    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-ui-ajuste\project\hooklight-ai\api\tests\operator_pending_ui.cjs:90:93 {
  log: [ "  - waiting for locator('[data-settings]') to be visible" ],
  name: 'TimeoutError'
}

```

## D13-UI-organization_directory_ui — FAIL

`organization_directory_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\organization_directory_ui\salida.log`.

```text
page.waitForFunction: Timeout 30000ms exceeded.
    at settled (C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\organization_directory_ui.cjs:39:26)
    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\organization_directory_ui.cjs:51:269 {
  log: [],
  name: 'TimeoutError'
}

```

## D13-UI-organization_logos_ui — FAIL

`organization_logos_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `ui-cierre\organization_logos_ui\salida.log`.

```text
locator.waitFor: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for locator('#review-screen') to be visible[22m
[2m    59 × locator resolved to hidden <section id="review-screen" class="review-screen hidden" aria-labelledby="review-title">…</section>[22m

    at fill (C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-cierre\project\hooklight-ai\api\tests\organization_logos_ui.cjs:45:41)
    at async C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-cierre\project\hooklight-ai\api\tests\organization_logos_ui.cjs:47:3 {
  log: [
    "  - waiting for locator('#review-screen') to be visible",
    '    59 × locator resolved to hidden <section id="review-screen" class="review-screen hidden" aria-labelledby="review-title">…</section>'
  ],
  name: 'TimeoutError'
}

```

## D13-UI-requests_directory_ui — FAIL

`requests_directory_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\requests_directory_ui\salida.log`.

```text
page.waitForFunction: Timeout 30000ms exceeded.
    at settled (C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\requests_directory_ui.cjs:40:28)
    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\requests_directory_ui.cjs:44:259 {
  log: [],
  name: 'TimeoutError'
}

```

## D13-UI-request_notifications_ui — FAIL

`request_notifications_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\request_notifications_ui\salida.log`.

```text
locator.click: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for locator('[data-notification-id]')[22m

    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\request_notifications_ui.cjs:36:48 {
  log: [ "  - waiting for locator('[data-notification-id]')" ],
  name: 'TimeoutError'
}

```

## D13-UI-revision_review_ui — FAIL

`revision_review_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\revision_review_ui\salida.log`.

```text
locator.click: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for locator('.nav-item[data-section="drafts"]')[22m

    at openDrafts (C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\revision_review_ui.cjs:71:148)
    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\revision_review_ui.cjs:73:13 {
  log: [ `  - waiting for locator('.nav-item[data-section="drafts"]')` ],
  name: 'TimeoutError'
}

```

## D13-UI-operator_post_manual_ui — FAIL

`operator_post_manual_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\operator_post_manual_ui\salida.log`.

```text
AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:
+ actual - expected

+ '¿Con qué querés trabajar?'
- 'Buen día'

    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\operator_post_manual_ui.cjs:103:75 {
  generatedMessage: true,
  code: 'ERR_ASSERTION',
  actual: '¿Con qué querés trabajar?',
  expected: 'Buen día',
  operator: 'strictEqual',
  diff: 'simple'
}

```

## D13-UI-operator_ux_ui — FAIL

`operator_ux_ui.cjs`

Clasificación: test desactualizado → test desactualizado. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `ui-cierre\operator_ux_ui\salida.log`.

```text
locator.innerText: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for locator('#password-help')[22m

    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-cierre\project\hooklight-ai\api\tests\operator_ux_ui.cjs:84:55 {
  log: [ "  - waiting for locator('#password-help')" ],
  name: 'TimeoutError'
}

```

## D13-UI-catalog_research_ui — FAIL

`catalog_research_ui.cjs`

Clasificación: dependencia del entorno → dependencia del entorno. excepción abierta; no demuestra falla del flujo real.

Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.

Evidencia: `head-ui\catalog_research_ui\salida.log`.

```text
Error: ENOENT: no such file or directory, open 'C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\outputs\catalog-research-20261029\coverage.json'
    at Object.readFileSync (node:fs:440:20)
    at C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\catalog_research_ui.cjs:7:30
    at Object.<anonymous> (C:\Users\marti\Desktop\UTN\TESIS\PHISHING-SIMULATION\Hooklight-Thesis\outputs\arreglos-qa1-F4-20261118\head-final\project\hooklight-ai\api\tests\catalog_research_ui.cjs:30:3)
    at Module._compile (node:internal/modules/cjs/loader:1760:14)
    at Object..js (node:internal/modules/cjs/loader:1893:10)
    at Module.load (node:internal/modules/cjs/loader:1480:32)
    at Module._load (node:internal/modules/cjs/loader:1299:12)
    at Tra
```
