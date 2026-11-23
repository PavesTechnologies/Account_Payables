--
-- PostgreSQL database dump
--


-- Dumped from database version 17.11
-- Dumped by pg_dump version 18.4

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: ap; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA ap;


--
-- Name: update_modified_column(); Type: FUNCTION; Schema: ap; Owner: -
--

CREATE FUNCTION ap.update_modified_column() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: accounting_export; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.accounting_export (
    export_id integer NOT NULL,
    export_format character varying(20) NOT NULL,
    date_from date NOT NULL,
    date_to date NOT NULL,
    voucher_count integer DEFAULT 0 NOT NULL,
    total_debit numeric(18,2) DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by character varying(100),
    file_name character varying(255),
    file_path character varying(500)
);


--
-- Name: accounting_export_export_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.accounting_export_export_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: accounting_export_export_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.accounting_export_export_id_seq OWNED BY ap.accounting_export.export_id;


--
-- Name: accounting_export_item; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.accounting_export_item (
    item_id integer NOT NULL,
    export_id integer NOT NULL,
    source_type character varying(10) NOT NULL,
    source_id integer NOT NULL,
    voucher_number character varying(40) NOT NULL,
    voucher_date date NOT NULL,
    amount numeric(18,2) NOT NULL
);


--
-- Name: accounting_export_item_item_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.accounting_export_item_item_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: accounting_export_item_item_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.accounting_export_item_item_id_seq OWNED BY ap.accounting_export_item.item_id;


--
-- Name: approval_policy; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.approval_policy (
    id bigint NOT NULL,
    name character varying(150) NOT NULL,
    department_id bigint,
    purchase_category_id bigint,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    description character varying(500),
    min_amount numeric(18,2),
    max_amount numeric(18,2),
    is_default boolean DEFAULT false NOT NULL,
    CONSTRAINT chk_approval_policy_amount_range CHECK (((min_amount IS NULL) OR (max_amount IS NULL) OR (min_amount <= max_amount)))
);


--
-- Name: approval_policy_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.approval_policy_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: approval_policy_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.approval_policy_id_seq OWNED BY ap.approval_policy.id;


--
-- Name: approval_policy_level; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.approval_policy_level (
    id bigint NOT NULL,
    approval_policy_id bigint NOT NULL,
    level_number integer NOT NULL,
    approver_type character varying(30) NOT NULL,
    approval_rule character varying(20) DEFAULT 'ANY_ONE'::character varying NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    role_code character varying(50),
    user_uuid uuid,
    CONSTRAINT chk_approval_policy_level_approval_rule CHECK (((approval_rule)::text = ANY ((ARRAY['ANY_ONE'::character varying, 'ALL'::character varying])::text[]))),
    CONSTRAINT chk_approval_policy_level_approver_type CHECK (((approver_type)::text = ANY ((ARRAY['DEPARTMENT_APPROVER'::character varying, 'ROLE'::character varying, 'USER'::character varying])::text[])))
);


--
-- Name: approval_policy_level_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.approval_policy_level_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: approval_policy_level_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.approval_policy_level_id_seq OWNED BY ap.approval_policy_level.id;


--
-- Name: approver_directory; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.approver_directory (
    id bigint NOT NULL,
    user_uuid uuid NOT NULL,
    employee_uuid uuid NOT NULL,
    department_uuid uuid,
    is_user_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    department_name character varying(255)
);


--
-- Name: approver_directory_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.approver_directory_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: approver_directory_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.approver_directory_id_seq OWNED BY ap.approver_directory.id;


--
-- Name: approver_directory_role; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.approver_directory_role (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_uuid uuid NOT NULL,
    role_id integer NOT NULL,
    role_code character varying(50) NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP
);


--
-- Name: audit_log; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.audit_log (
    audit_log_id bigint NOT NULL,
    table_name character varying(50) NOT NULL,
    record_id integer NOT NULL,
    action character varying(50) NOT NULL,
    changed_by character varying(100),
    changed_at timestamp without time zone DEFAULT now() NOT NULL,
    old_values jsonb,
    new_values jsonb
);


--
-- Name: audit_log_audit_log_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.audit_log_audit_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_log_audit_log_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.audit_log_audit_log_id_seq OWNED BY ap.audit_log.audit_log_id;


--
-- Name: bulk_import_job; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.bulk_import_job (
    job_id integer NOT NULL,
    kind character varying(20) NOT NULL,
    source character varying(20) DEFAULT 'MANUAL_UPLOAD'::character varying NOT NULL,
    status character varying(20) DEFAULT 'VALIDATING'::character varying NOT NULL,
    file_name character varying(255) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    auto_record boolean DEFAULT false NOT NULL,
    source_reference character varying(500),
    file_path character varying(500),
    error_message text,
    created_by character varying(100),
    created_by_name character varying(200),
    completed_at timestamp with time zone,
    CONSTRAINT bulk_import_job_kind_chk CHECK (((kind)::text = ANY ((ARRAY['PAYMENTS'::character varying, 'TDS_CHALLANS'::character varying, 'TDS_FILINGS'::character varying])::text[]))),
    CONSTRAINT bulk_import_job_source_chk CHECK (((source)::text = ANY ((ARRAY['MANUAL_UPLOAD'::character varying, 'SHAREPOINT'::character varying])::text[]))),
    CONSTRAINT bulk_import_job_status_chk CHECK (((status)::text = ANY ((ARRAY['VALIDATING'::character varying, 'VALIDATED'::character varying, 'RECORDING'::character varying, 'COMPLETED'::character varying, 'NEEDS_REVIEW'::character varying, 'FAILED'::character varying])::text[])))
);


--
-- Name: bulk_import_job_job_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.bulk_import_job_job_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: bulk_import_job_job_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.bulk_import_job_job_id_seq OWNED BY ap.bulk_import_job.job_id;


--
-- Name: bulk_import_row; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.bulk_import_row (
    row_id integer NOT NULL,
    job_id integer NOT NULL,
    row_number integer NOT NULL,
    status character varying(20) DEFAULT 'PENDING'::character varying NOT NULL,
    data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    group_key character varying(200),
    invoice_id integer,
    document_name character varying(255),
    document_path character varying(500),
    extracted jsonb,
    messages jsonb,
    result_reference character varying(100),
    recorded_by character varying(100),
    recorded_at timestamp with time zone,
    CONSTRAINT bulk_import_row_status_chk CHECK (((status)::text = ANY ((ARRAY['PENDING'::character varying, 'READY'::character varying, 'NEEDS_REVIEW'::character varying, 'ERROR'::character varying, 'RECORDED'::character varying, 'SKIPPED'::character varying])::text[])))
);


--
-- Name: bulk_import_row_row_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.bulk_import_row_row_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: bulk_import_row_row_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.bulk_import_row_row_id_seq OWNED BY ap.bulk_import_row.row_id;


--
-- Name: cdc_failure_log; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.cdc_failure_log (
    id bigint NOT NULL,
    kafka_topic character varying(255) NOT NULL,
    kafka_partition integer NOT NULL,
    kafka_offset bigint NOT NULL,
    entity_type character varying(50) NOT NULL,
    entity_key character varying(255),
    operation character varying(20),
    failure_type character varying(50) NOT NULL,
    error_message text,
    raw_payload jsonb,
    retry_count integer DEFAULT 0 NOT NULL,
    max_retries integer DEFAULT 5 NOT NULL,
    status character varying(20) DEFAULT 'FAILED'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: cdc_failure_log_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.cdc_failure_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: cdc_failure_log_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.cdc_failure_log_id_seq OWNED BY ap.cdc_failure_log.id;


--
-- Name: country; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.country (
    country_id integer NOT NULL,
    country_name character varying(100) NOT NULL,
    country_code character(2) NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: country_country_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.country_country_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: country_country_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.country_country_id_seq OWNED BY ap.country.country_id;


--
-- Name: currency; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.currency (
    currency_id integer NOT NULL,
    currency_name character varying(50) NOT NULL,
    currency_code character(3) NOT NULL,
    symbol character varying(10) NOT NULL,
    decimal_places smallint DEFAULT 2 NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: currency_currency_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.currency_currency_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: currency_currency_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.currency_currency_id_seq OWNED BY ap.currency.currency_id;


--
-- Name: department; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.department (
    id bigint NOT NULL,
    code character varying(50) NOT NULL,
    name character varying(150) NOT NULL,
    description text,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: department_approver; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.department_approver (
    id bigint NOT NULL,
    department_id bigint NOT NULL,
    user_uuid uuid NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by character varying(100)
);


--
-- Name: department_approver_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.department_approver_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: department_approver_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.department_approver_id_seq OWNED BY ap.department_approver.id;


--
-- Name: department_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.department_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: department_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.department_id_seq OWNED BY ap.department.id;


--
-- Name: department_purchase_category; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.department_purchase_category (
    department_id bigint NOT NULL,
    purchase_category_id bigint NOT NULL
);


--
-- Name: eos_department_cache; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.eos_department_cache (
    department_uuid uuid NOT NULL,
    department_name character varying(255),
    is_active boolean DEFAULT true NOT NULL,
    raw_payload jsonb,
    source_ts_ms bigint,
    synced_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: eos_employee_cache; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.eos_employee_cache (
    employee_uuid uuid NOT NULL,
    department_uuid uuid,
    is_active boolean DEFAULT true NOT NULL,
    raw_payload jsonb,
    source_ts_ms bigint,
    synced_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: goods_receipt; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.goods_receipt (
    grn_id integer NOT NULL,
    po_id bigint,
    vendor_id integer NOT NULL,
    file_path character varying(500),
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    grn_number character varying(50),
    receipt_date date
);


--
-- Name: goods_receipt_grn_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.goods_receipt_grn_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: goods_receipt_grn_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.goods_receipt_grn_id_seq OWNED BY ap.goods_receipt.grn_id;


--
-- Name: goods_receipt_line; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.goods_receipt_line (
    grn_line_id integer NOT NULL,
    grn_id integer NOT NULL,
    description character varying(255) NOT NULL,
    received_quantity numeric(18,4) NOT NULL,
    po_line_id integer,
    item_code character varying(50)
);


--
-- Name: goods_receipt_line_grn_line_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.goods_receipt_line_grn_line_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: goods_receipt_line_grn_line_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.goods_receipt_line_grn_line_id_seq OWNED BY ap.goods_receipt_line.grn_line_id;


--
-- Name: gstr2b_entry; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.gstr2b_entry (
    entry_id integer NOT NULL,
    import_id integer NOT NULL,
    supplier_gstin character varying(15) NOT NULL,
    doc_type character varying(5) NOT NULL,
    doc_number character varying(60) NOT NULL,
    taxable_value numeric(18,2) DEFAULT 0 NOT NULL,
    igst numeric(18,2) DEFAULT 0 NOT NULL,
    cgst numeric(18,2) DEFAULT 0 NOT NULL,
    sgst numeric(18,2) DEFAULT 0 NOT NULL,
    cess numeric(18,2) DEFAULT 0 NOT NULL,
    match_status character varying(20) NOT NULL,
    supplier_name character varying(200),
    doc_date date,
    itc_available boolean,
    itc_unavailable_reason character varying(200),
    supplier_filed_on date,
    matched_invoice_id integer,
    tax_difference numeric(18,2),
    note character varying(300),
    doc_key character varying(80),
    is_amendment boolean DEFAULT false NOT NULL,
    original_doc_number character varying(60),
    original_doc_date date,
    place_of_supply character varying(2),
    reverse_charge boolean,
    matched_note_id integer,
    field_comparison jsonb,
    mismatch_reasons jsonb,
    review_status character varying(20),
    reviewed_by character varying(100),
    reviewed_at timestamp with time zone,
    review_remarks character varying(1000),
    section character varying(40),
    source_row integer,
    irn character varying(64),
    irn_date date,
    source_type character varying(30),
    supplier_return_period character varying(10),
    applicable_tax_rate_pct numeric(5,2),
    itc_reversal boolean DEFAULT false NOT NULL,
    source_values jsonb,
    mapping_source character varying(10) DEFAULT 'AUTO'::character varying NOT NULL,
    mapped_by character varying(100),
    mapped_at timestamp with time zone,
    mapping_comments character varying(1000),
    is_demo boolean DEFAULT false NOT NULL,
    CONSTRAINT gstr2b_entry_mapping_chk CHECK (((mapping_source)::text = ANY ((ARRAY['AUTO'::character varying, 'MANUAL'::character varying])::text[]))),
    CONSTRAINT gstr2b_entry_review_chk CHECK (((review_status IS NULL) OR ((review_status)::text = ANY ((ARRAY['ACCEPTED'::character varying, 'ON_HOLD'::character varying])::text[])))),
    CONSTRAINT gstr2b_entry_status_chk CHECK (((match_status)::text = ANY ((ARRAY['MATCHED'::character varying, 'PARTIALLY_MATCHED'::character varying, 'MISMATCH'::character varying, 'NOT_IN_BOOKS'::character varying, 'POTENTIAL_DUPLICATE'::character varying, 'AMENDED'::character varying, 'CREDIT_NOTE_MISMATCH'::character varying, 'REVIEW_REQUIRED'::character varying])::text[])))
);


--
-- Name: gstr2b_entry_entry_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.gstr2b_entry_entry_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gstr2b_entry_entry_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.gstr2b_entry_entry_id_seq OWNED BY ap.gstr2b_entry.entry_id;


--
-- Name: gstr2b_import; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.gstr2b_import (
    import_id integer NOT NULL,
    return_period date NOT NULL,
    uploaded_at timestamp with time zone DEFAULT now() NOT NULL,
    is_current boolean DEFAULT true NOT NULL,
    file_name character varying(255),
    file_path character varying(500),
    source_format character varying(10),
    buyer_gstin character varying(15),
    generated_on date,
    uploaded_by character varying(100),
    file_sha256 character varying(64),
    import_status character varying(30) DEFAULT 'COMPLETED'::character varying NOT NULL,
    total_records integer DEFAULT 0 NOT NULL,
    success_records integer DEFAULT 0 NOT NULL,
    failed_records integer DEFAULT 0 NOT NULL,
    errors jsonb,
    financial_year character varying(7),
    skipped_records integer DEFAULT 0 NOT NULL,
    is_demo boolean DEFAULT false NOT NULL,
    CONSTRAINT gstr2b_import_status_chk CHECK (((import_status)::text = ANY ((ARRAY['COMPLETED'::character varying, 'COMPLETED_WITH_ERRORS'::character varying, 'FAILED'::character varying])::text[])))
);


--
-- Name: gstr2b_import_import_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.gstr2b_import_import_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gstr2b_import_import_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.gstr2b_import_import_id_seq OWNED BY ap.gstr2b_import.import_id;


--
-- Name: gstr2b_review; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.gstr2b_review (
    review_id integer NOT NULL,
    entry_id integer NOT NULL,
    decision character varying(20) NOT NULL,
    remarks character varying(1000) NOT NULL,
    match_status character varying(20) NOT NULL,
    reviewed_by character varying(100) NOT NULL,
    reviewed_at timestamp with time zone DEFAULT now() NOT NULL,
    previous_review character varying(20),
    CONSTRAINT gstr2b_review_decision_chk CHECK (((decision)::text = ANY ((ARRAY['ACCEPTED'::character varying, 'ON_HOLD'::character varying, 'CLEARED'::character varying])::text[])))
);


--
-- Name: gstr2b_review_review_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.gstr2b_review_review_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gstr2b_review_review_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.gstr2b_review_review_id_seq OWNED BY ap.gstr2b_review.review_id;


--
-- Name: gstr3b_filing; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.gstr3b_filing (
    filing_id integer NOT NULL,
    return_period date NOT NULL,
    financial_year character varying(7) NOT NULL,
    filing_status character varying(20) DEFAULT 'FILED'::character varying NOT NULL,
    filing_date date NOT NULL,
    arn character varying(20) NOT NULL,
    recorded_by character varying(100) NOT NULL,
    recorded_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    evidence_reference character varying(500),
    remarks character varying(1000),
    verified_by character varying(100),
    verified_at timestamp with time zone,
    self_verified boolean DEFAULT false NOT NULL,
    CONSTRAINT gstr3b_filing_period_first_chk CHECK ((EXTRACT(day FROM return_period) = (1)::numeric)),
    CONSTRAINT gstr3b_filing_status_chk CHECK (((filing_status)::text = ANY ((ARRAY['FILED'::character varying, 'VERIFIED'::character varying])::text[]))),
    CONSTRAINT gstr3b_filing_verifier_chk CHECK (((verified_by IS NULL) OR ((verified_by)::text <> (recorded_by)::text)))
);


--
-- Name: gstr3b_filing_filing_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.gstr3b_filing_filing_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gstr3b_filing_filing_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.gstr3b_filing_filing_id_seq OWNED BY ap.gstr3b_filing.filing_id;


--
-- Name: inbound_document; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.inbound_document (
    inbound_document_id integer NOT NULL,
    source_type character varying(20) DEFAULT 'EMAIL'::character varying NOT NULL,
    email_from character varying(200),
    email_subject character varying(255),
    email_message_id character varying(255),
    received_at timestamp without time zone DEFAULT now() NOT NULL,
    file_name character varying(255) NOT NULL,
    file_path character varying(500) NOT NULL,
    extraction_status character varying(20) DEFAULT 'PENDING'::character varying NOT NULL,
    extraction_confidence numeric(5,2),
    raw_extracted_data jsonb,
    vendor_id integer,
    invoice_id integer,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: inbound_document_inbound_document_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.inbound_document_inbound_document_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: inbound_document_inbound_document_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.inbound_document_inbound_document_id_seq OWNED BY ap.inbound_document.inbound_document_id;


--
-- Name: invoice; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice (
    invoice_id integer NOT NULL,
    invoice_number character varying(50) NOT NULL,
    vendor_id integer NOT NULL,
    inbound_document_id integer,
    invoice_type character varying(20) DEFAULT 'NON_PO'::character varying NOT NULL,
    po_id integer,
    grn_id integer,
    invoice_date date NOT NULL,
    due_date date NOT NULL,
    payment_term_id integer,
    currency_id integer NOT NULL,
    gross_amount numeric(18,2) NOT NULL,
    discount_amount numeric(18,2) DEFAULT 0 NOT NULL,
    tax_amount numeric(18,2) DEFAULT 0 NOT NULL,
    net_amount numeric(18,2) NOT NULL,
    amount_paid numeric(18,2) DEFAULT 0 NOT NULL,
    status_id integer,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT now() NOT NULL,
    department_id bigint,
    purchase_category_id bigint
);


--
-- Name: invoice_approval; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_approval (
    invoice_approval_id integer NOT NULL,
    invoice_id integer NOT NULL,
    approval_policy_id bigint NOT NULL,
    status character varying(20) DEFAULT 'PENDING'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    invoice_issue_id integer,
    completed_at timestamp with time zone,
    CONSTRAINT chk_invoice_approval_status CHECK (((status)::text = ANY ((ARRAY['PENDING'::character varying, 'IN_PROGRESS'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying, 'CANCELLED'::character varying])::text[])))
);


--
-- Name: invoice_approval_legacy; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_approval_legacy (
    invoice_approval_id integer NOT NULL,
    invoice_id integer NOT NULL,
    invoice_issue_id integer,
    approver_name character varying(150) NOT NULL,
    decision character varying(20) DEFAULT 'PENDING'::character varying NOT NULL,
    comments character varying(500),
    decided_at timestamp without time zone,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: invoice_approval_invoice_approval_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_approval_invoice_approval_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_approval_invoice_approval_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_approval_invoice_approval_id_seq OWNED BY ap.invoice_approval_legacy.invoice_approval_id;


--
-- Name: invoice_approval_invoice_approval_id_seq1; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_approval_invoice_approval_id_seq1
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_approval_invoice_approval_id_seq1; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_approval_invoice_approval_id_seq1 OWNED BY ap.invoice_approval.invoice_approval_id;


--
-- Name: invoice_approval_step; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_approval_step (
    id bigint NOT NULL,
    invoice_approval_id integer NOT NULL,
    level_number integer NOT NULL,
    approver_type character varying(30) NOT NULL,
    approval_rule character varying(20) NOT NULL,
    status character varying(20) DEFAULT 'WAITING'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    role_code character varying(50),
    department_id bigint,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    CONSTRAINT chk_invoice_approval_step_approval_rule CHECK (((approval_rule)::text = ANY ((ARRAY['ANY_ONE'::character varying, 'ALL'::character varying])::text[]))),
    CONSTRAINT chk_invoice_approval_step_approver_type CHECK (((approver_type)::text = ANY ((ARRAY['DEPARTMENT_APPROVER'::character varying, 'ROLE'::character varying, 'USER'::character varying])::text[]))),
    CONSTRAINT chk_invoice_approval_step_status CHECK (((status)::text = ANY ((ARRAY['WAITING'::character varying, 'PENDING'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying, 'SKIPPED'::character varying, 'CANCELLED'::character varying])::text[])))
);


--
-- Name: invoice_approval_step_approver; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_approval_step_approver (
    id bigint NOT NULL,
    approval_step_id bigint NOT NULL,
    user_uuid uuid NOT NULL,
    status character varying(20) DEFAULT 'WAITING'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_at timestamp with time zone,
    comments character varying(500),
    CONSTRAINT chk_invoice_approval_step_approver_status CHECK (((status)::text = ANY ((ARRAY['WAITING'::character varying, 'PENDING'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying, 'SKIPPED'::character varying])::text[])))
);


--
-- Name: invoice_approval_step_approver_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_approval_step_approver_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_approval_step_approver_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_approval_step_approver_id_seq OWNED BY ap.invoice_approval_step_approver.id;


--
-- Name: invoice_approval_step_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_approval_step_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_approval_step_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_approval_step_id_seq OWNED BY ap.invoice_approval_step.id;


--
-- Name: invoice_assignment; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_assignment (
    invoice_id integer NOT NULL,
    assignee_user_id character varying(100) NOT NULL,
    source character varying(20) NOT NULL,
    assigned_at timestamp with time zone DEFAULT now() NOT NULL,
    assigned_by character varying(100),
    rule_id integer,
    note character varying(300),
    CONSTRAINT invoice_assignment_source_chk CHECK (((source)::text = ANY ((ARRAY['RULE'::character varying, 'CLAIM'::character varying, 'REASSIGN'::character varying])::text[])))
);


--
-- Name: invoice_attachment; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_attachment (
    invoice_attachment_id integer NOT NULL,
    invoice_id integer NOT NULL,
    file_name character varying(255) NOT NULL,
    file_path character varying(500) NOT NULL,
    uploaded_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: invoice_attachment_invoice_attachment_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_attachment_invoice_attachment_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_attachment_invoice_attachment_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_attachment_invoice_attachment_id_seq OWNED BY ap.invoice_attachment.invoice_attachment_id;


--
-- Name: invoice_gst; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_gst (
    invoice_id integer NOT NULL,
    taxable_value numeric(18,2) DEFAULT 0 NOT NULL,
    cgst numeric(18,2) DEFAULT 0 NOT NULL,
    sgst numeric(18,2) DEFAULT 0 NOT NULL,
    igst numeric(18,2) DEFAULT 0 NOT NULL,
    cess numeric(18,2) DEFAULT 0 NOT NULL,
    itc_eligibility character varying(30) DEFAULT 'ELIGIBLE'::character varying NOT NULL,
    itc_status character varying(20) DEFAULT 'PENDING'::character varying NOT NULL,
    irn_status character varying(20) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    reverse_charge boolean DEFAULT false NOT NULL,
    eligibility_locked boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    supplier_gstin character varying(15),
    supply_type character varying(10),
    place_of_supply character varying(2),
    eligibility_reason text,
    eligibility_set_by character varying(100),
    einvoice_applicable boolean,
    irn character varying(64),
    ack_no character varying(30),
    claim_period date,
    claimed_at timestamp with time zone,
    claimed_by character varying(100),
    reversal_due_date date,
    reversal_period date,
    reversed_at timestamp with time zone,
    reversed_by character varying(100),
    reclaim_period date,
    reclaimed_at timestamp with time zone,
    eligible_igst numeric(18,2),
    eligible_cgst numeric(18,2),
    eligible_sgst numeric(18,2),
    eligible_cess numeric(18,2),
    eligibility_reviewed_at timestamp with time zone,
    eligibility_comments character varying(1000),
    approval_status character varying(30) DEFAULT 'NOT_REVIEWED'::character varying NOT NULL,
    approval_period date,
    approved_igst numeric(18,2),
    approved_cgst numeric(18,2),
    approved_sgst numeric(18,2),
    approved_cess numeric(18,2),
    approved_by character varying(100),
    approved_at timestamp with time zone,
    approval_comments character varying(1000),
    CONSTRAINT invoice_gst_approval_chk CHECK (((approval_status)::text = ANY ((ARRAY['NOT_REVIEWED'::character varying, 'UNDER_REVIEW'::character varying, 'APPROVED_FOR_GSTR3B'::character varying, 'REJECTED_FOR_CLAIM'::character varying])::text[]))),
    CONSTRAINT invoice_gst_eligibility_chk CHECK (((itc_eligibility)::text = ANY ((ARRAY['ELIGIBLE'::character varying, 'REVIEW'::character varying, 'BLOCKED'::character varying, 'NOT_CLAIMABLE'::character varying, 'INELIGIBLE'::character varying, 'REQUIRES_CLARIFICATION'::character varying])::text[]))),
    CONSTRAINT invoice_gst_eligible_amounts_chk CHECK ((((eligible_igst IS NULL) OR ((eligible_igst >= (0)::numeric) AND (eligible_igst <= igst))) AND ((eligible_cgst IS NULL) OR ((eligible_cgst >= (0)::numeric) AND (eligible_cgst <= cgst))) AND ((eligible_sgst IS NULL) OR ((eligible_sgst >= (0)::numeric) AND (eligible_sgst <= sgst))) AND ((eligible_cess IS NULL) OR ((eligible_cess >= (0)::numeric) AND (eligible_cess <= cess))))),
    CONSTRAINT invoice_gst_irn_chk CHECK (((irn_status)::text = ANY ((ARRAY['PRESENT'::character varying, 'MISSING'::character varying, 'NOT_REQUIRED'::character varying, 'UNKNOWN'::character varying])::text[]))),
    CONSTRAINT invoice_gst_status_chk CHECK (((itc_status)::text = ANY ((ARRAY['PENDING'::character varying, 'CLAIMED'::character varying, 'PARTIALLY_CLAIMED'::character varying, 'REVERSED'::character varying, 'NOT_CLAIMABLE'::character varying])::text[])))
);


--
-- Name: invoice_invoice_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_invoice_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_invoice_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_invoice_id_seq OWNED BY ap.invoice.invoice_id;


--
-- Name: invoice_issue; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_issue (
    invoice_issue_id integer NOT NULL,
    invoice_id integer NOT NULL,
    issue_source character varying(20) NOT NULL,
    issue_type character varying(50) NOT NULL,
    severity character varying(10) DEFAULT 'ERROR'::character varying NOT NULL,
    result character varying(10),
    description character varying(255),
    status_id integer,
    resolved_by character varying(100),
    resolved_at timestamp without time zone,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    CONSTRAINT invoice_issue_severity_check CHECK (((severity)::text = ANY (ARRAY[('INFO'::character varying)::text, ('WARNING'::character varying)::text, ('ERROR'::character varying)::text])))
);


--
-- Name: invoice_issue_invoice_issue_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_issue_invoice_issue_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_issue_invoice_issue_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_issue_invoice_issue_id_seq OWNED BY ap.invoice_issue.invoice_issue_id;


--
-- Name: invoice_line; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_line (
    invoice_line_id integer NOT NULL,
    invoice_id integer NOT NULL,
    line_number smallint NOT NULL,
    description character varying(255) NOT NULL,
    quantity numeric(18,4) DEFAULT 1 NOT NULL,
    unit_price numeric(18,4) NOT NULL,
    line_amount numeric(18,2) NOT NULL,
    tax_type_id integer,
    tax_amount numeric(18,2) DEFAULT 0 NOT NULL,
    po_line_id integer
);


--
-- Name: invoice_line_invoice_line_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_line_invoice_line_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_line_invoice_line_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_line_invoice_line_id_seq OWNED BY ap.invoice_line.invoice_line_id;


--
-- Name: invoice_payment_term; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_payment_term (
    invoice_id integer NOT NULL,
    invoice_terms_text character varying(500),
    invoice_term_days smallint,
    invoice_due_date_printed date,
    po_terms_text character varying(500),
    po_term_days smallint,
    vendor_master_term_id integer,
    vendor_master_term_days smallint,
    agreement_id integer,
    agreement_term_days smallint,
    reference_source character varying(20) DEFAULT 'NONE'::character varying NOT NULL,
    applied_term_days smallint,
    suggested_term_days smallint,
    due_basis character varying(20) DEFAULT 'INVOICE_DATE'::character varying NOT NULL,
    basis_date date,
    contractual_due_date date,
    statutory_due_date date,
    statutory_rule character varying(50),
    effective_due_date date,
    due_date_verified boolean DEFAULT false NOT NULL,
    validation_status character varying(20) DEFAULT 'REVIEW_REQUIRED'::character varying NOT NULL,
    reason_code character varying(50),
    reason_detail character varying(500),
    checked_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    verified_by character varying(100),
    verified_at timestamp without time zone,
    verification_remarks text,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT invoice_payment_term_basis_chk CHECK (((due_basis)::text = ANY ((ARRAY['INVOICE_DATE'::character varying, 'GRN_DATE'::character varying])::text[]))),
    CONSTRAINT invoice_payment_term_source_chk CHECK (((reference_source)::text = ANY ((ARRAY['PO'::character varying, 'AGREEMENT'::character varying, 'VENDOR_MASTER'::character varying, 'MANUAL'::character varying, 'NONE'::character varying])::text[]))),
    CONSTRAINT invoice_payment_term_status_chk CHECK (((validation_status)::text = ANY ((ARRAY['COMPLIANT'::character varying, 'MISMATCH'::character varying, 'REVIEW_REQUIRED'::character varying, 'VERIFIED_OVERRIDE'::character varying])::text[])))
);


--
-- Name: invoice_tds; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_tds (
    id integer NOT NULL,
    invoice_id integer NOT NULL,
    tds_applicable boolean DEFAULT false NOT NULL,
    payment_nature_id integer,
    tds_rule_id integer,
    tds_rate_rule_id integer,
    taxable_base numeric(18,2),
    tds_rate numeric(7,4),
    tds_amount numeric(18,2),
    threshold_amount numeric(18,2),
    prior_period_aggregate numeric(18,2) DEFAULT 0,
    current_transaction_amount numeric(18,2),
    aggregate_amount numeric(18,2),
    pan_status character varying(30),
    entity_type character varying(50),
    determination_status character varying(30) DEFAULT 'PENDING'::character varying NOT NULL,
    determination_reason text,
    determined_at timestamp without time zone,
    determined_by character varying(100),
    verified_at timestamp without time zone,
    verified_by character varying(100),
    remarks text,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    gstin_status character varying(30),
    gstin_checked_at timestamp without time zone,
    threshold_type character varying(20),
    residency_type character varying(30),
    rule_snapshot jsonb,
    CONSTRAINT invoice_tds_amount_chk CHECK (((tds_amount IS NULL) OR (tds_amount >= (0)::numeric))),
    CONSTRAINT invoice_tds_amounts_chk CHECK (((taxable_base IS NULL) OR (taxable_base >= (0)::numeric))),
    CONSTRAINT invoice_tds_determination_status_chk CHECK (((determination_status)::text = ANY ((ARRAY['PENDING'::character varying, 'DETERMINED'::character varying, 'VERIFIED'::character varying])::text[]))),
    CONSTRAINT invoice_tds_rate_chk CHECK (((tds_rate IS NULL) OR (tds_rate >= (0)::numeric)))
);


--
-- Name: invoice_tds_document; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_tds_document (
    id integer NOT NULL,
    invoice_tds_tracking_id integer NOT NULL,
    document_type character varying(30) DEFAULT 'OTHER'::character varying NOT NULL,
    file_name character varying(255) NOT NULL,
    file_path character varying(500) NOT NULL,
    content_type character varying(100),
    file_size integer,
    uploaded_by character varying(100),
    uploaded_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT invoice_tds_document_type_chk CHECK (((document_type)::text = ANY ((ARRAY['CHALLAN'::character varying, 'CERTIFICATE'::character varying, 'FILING_ACKNOWLEDGEMENT'::character varying, 'OTHER'::character varying])::text[])))
);


--
-- Name: invoice_tds_document_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.invoice_tds_document ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.invoice_tds_document_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: invoice_tds_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.invoice_tds ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.invoice_tds_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: invoice_tds_tracking; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_tds_tracking (
    id integer NOT NULL,
    invoice_id integer NOT NULL,
    tracking_status character varying(30) DEFAULT 'TDS_PENDING'::character varying NOT NULL,
    deduction_date date,
    challan_number character varying(50),
    bsr_code character varying(20),
    deposit_date date,
    filing_date date,
    filing_reference character varying(100),
    remarks text,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT invoice_tds_tracking_dates_chk CHECK ((((deposit_date IS NULL) OR (deduction_date IS NULL) OR (deposit_date >= deduction_date)) AND ((filing_date IS NULL) OR (deposit_date IS NULL) OR (filing_date >= deposit_date)))),
    CONSTRAINT invoice_tds_tracking_status_chk CHECK (((tracking_status)::text = ANY ((ARRAY['TDS_PENDING'::character varying, 'TDS_DEDUCTED'::character varying, 'TDS_DEPOSITED'::character varying, 'TDS_FILED'::character varying])::text[])))
);


--
-- Name: invoice_tds_tracking_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.invoice_tds_tracking ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.invoice_tds_tracking_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: invoice_upload_batch; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_upload_batch (
    batch_id integer NOT NULL,
    source_type character varying(20) DEFAULT 'MANUAL_UPLOAD'::character varying NOT NULL,
    status character varying(20) DEFAULT 'QUEUED'::character varying NOT NULL,
    total_files integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    source_name character varying(255),
    source_reference character varying(500),
    uploaded_by character varying(100),
    uploaded_by_name character varying(200),
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    email_from character varying(320),
    email_subject character varying(500),
    email_received_at timestamp with time zone,
    sender_known boolean,
    CONSTRAINT invoice_upload_batch_source_chk CHECK (((source_type)::text = ANY ((ARRAY['MANUAL_UPLOAD'::character varying, 'EMAIL'::character varying])::text[]))),
    CONSTRAINT invoice_upload_batch_status_chk CHECK (((status)::text = ANY ((ARRAY['QUEUED'::character varying, 'PROCESSING'::character varying, 'COMPLETED'::character varying, 'NEEDS_ATTENTION'::character varying])::text[])))
);


--
-- Name: invoice_upload_batch_batch_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_upload_batch_batch_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_upload_batch_batch_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_upload_batch_batch_id_seq OWNED BY ap.invoice_upload_batch.batch_id;


--
-- Name: invoice_upload_batch_item; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.invoice_upload_batch_item (
    item_id integer NOT NULL,
    batch_id integer NOT NULL,
    sequence_no smallint NOT NULL,
    file_name character varying(255) NOT NULL,
    status character varying(20) DEFAULT 'QUEUED'::character varying NOT NULL,
    attempt_count smallint DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    content_type character varying(100),
    file_size bigint,
    file_sha256 character varying(64),
    file_path character varying(500),
    error_code character varying(40),
    error_message text,
    extracted_data jsonb,
    validation_result jsonb,
    invoice_id integer,
    duplicate_of_item_id integer,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    CONSTRAINT invoice_upload_batch_item_status_chk CHECK (((status)::text = ANY ((ARRAY['QUEUED'::character varying, 'PROCESSING'::character varying, 'CREATED'::character varying, 'VENDOR_NOT_FOUND'::character varying, 'DUPLICATE'::character varying, 'FAILED'::character varying, 'SKIPPED'::character varying])::text[])))
);


--
-- Name: invoice_upload_batch_item_item_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.invoice_upload_batch_item_item_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: invoice_upload_batch_item_item_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.invoice_upload_batch_item_item_id_seq OWNED BY ap.invoice_upload_batch_item.item_id;


--
-- Name: itc_claim_allocation; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.itc_claim_allocation (
    allocation_id integer NOT NULL,
    invoice_id integer NOT NULL,
    return_period date NOT NULL,
    entry_type character varying(10) NOT NULL,
    igst numeric(18,2) DEFAULT 0 NOT NULL,
    cgst numeric(18,2) DEFAULT 0 NOT NULL,
    sgst numeric(18,2) DEFAULT 0 NOT NULL,
    cess numeric(18,2) DEFAULT 0 NOT NULL,
    created_by character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    filing_id integer,
    reason character varying(500),
    CONSTRAINT itc_allocation_amounts_chk CHECK (((igst >= (0)::numeric) AND (cgst >= (0)::numeric) AND (sgst >= (0)::numeric) AND (cess >= (0)::numeric) AND ((((igst + cgst) + sgst) + cess) > (0)::numeric))),
    CONSTRAINT itc_allocation_claim_filing_chk CHECK ((((entry_type)::text = 'REVERSAL'::text) OR (filing_id IS NOT NULL))),
    CONSTRAINT itc_allocation_type_chk CHECK (((entry_type)::text = ANY ((ARRAY['CLAIM'::character varying, 'REVERSAL'::character varying, 'RECLAIM'::character varying])::text[])))
);


--
-- Name: itc_claim_allocation_allocation_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.itc_claim_allocation_allocation_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: itc_claim_allocation_allocation_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.itc_claim_allocation_allocation_id_seq OWNED BY ap.itc_claim_allocation.allocation_id;


--
-- Name: nda_template; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.nda_template (
    id bigint NOT NULL,
    code character varying(50) NOT NULL,
    name character varying(150) NOT NULL,
    version character varying(20) NOT NULL,
    body text NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL,
    created_by character varying(100),
    updated_by character varying(100)
);


--
-- Name: nda_template_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.nda_template_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: nda_template_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.nda_template_id_seq OWNED BY ap.nda_template.id;


--
-- Name: notification; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.notification (
    id bigint NOT NULL,
    recipient_user_uuid uuid NOT NULL,
    notification_type character varying(60) NOT NULL,
    title character varying(255) NOT NULL,
    message text NOT NULL,
    priority character varying(10) DEFAULT 'MEDIUM'::character varying NOT NULL,
    entity_type character varying(50) NOT NULL,
    entity_id character varying(64) NOT NULL,
    is_read boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    dedupe_key character varying(512) NOT NULL,
    read_at timestamp with time zone,
    resolved_at timestamp with time zone,
    triggered_by character varying(100),
    payload jsonb,
    CONSTRAINT chk_notification_priority CHECK (((priority)::text = ANY ((ARRAY['LOW'::character varying, 'MEDIUM'::character varying, 'HIGH'::character varying, 'CRITICAL'::character varying])::text[])))
);


--
-- Name: notification_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.notification_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: notification_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.notification_id_seq OWNED BY ap.notification.id;


--
-- Name: payment; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.payment (
    payment_id integer NOT NULL,
    vendor_id integer NOT NULL,
    vendor_bank_id integer,
    scheduled_date date NOT NULL,
    payment_date date,
    total_amount numeric(18,2) NOT NULL,
    currency_id integer NOT NULL,
    payment_method character varying(30) NOT NULL,
    reference_number character varying(100),
    status_id integer,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT now() NOT NULL,
    remarks text
);


--
-- Name: payment_document; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.payment_document (
    payment_document_id integer NOT NULL,
    payment_id integer NOT NULL,
    document_type character varying(30) DEFAULT 'RECEIPT'::character varying NOT NULL,
    file_name character varying(255) NOT NULL,
    file_path character varying(500) NOT NULL,
    content_type character varying(100),
    file_size integer,
    uploaded_by character varying(100),
    uploaded_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT payment_document_type_chk CHECK (((document_type)::text = ANY ((ARRAY['RECEIPT'::character varying, 'OTHER'::character varying])::text[])))
);


--
-- Name: payment_document_payment_document_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.payment_document ALTER COLUMN payment_document_id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.payment_document_payment_document_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: payment_invoice; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.payment_invoice (
    payment_invoice_id integer NOT NULL,
    payment_id integer NOT NULL,
    invoice_id integer NOT NULL,
    allocated_amount numeric(18,2) NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: payment_invoice_payment_invoice_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.payment_invoice_payment_invoice_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: payment_invoice_payment_invoice_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.payment_invoice_payment_invoice_id_seq OWNED BY ap.payment_invoice.payment_invoice_id;


--
-- Name: payment_payment_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.payment_payment_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: payment_payment_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.payment_payment_id_seq OWNED BY ap.payment.payment_id;


--
-- Name: payment_run; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.payment_run (
    run_id integer NOT NULL,
    name character varying(150) NOT NULL,
    value_date date NOT NULL,
    status character varying(20) DEFAULT 'DRAFT'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by character varying(100),
    submitted_by character varying(100),
    submitted_at timestamp with time zone,
    approved_by character varying(100),
    approved_at timestamp with time zone,
    decision_remarks character varying(500),
    file_format character varying(30),
    file_generated_at timestamp with time zone,
    file_generated_by character varying(100),
    sent_at timestamp with time zone,
    sent_by character varying(100),
    completed_at timestamp with time zone,
    notes text,
    CONSTRAINT payment_run_status_chk CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'SUBMITTED'::character varying, 'APPROVED'::character varying, 'SENT'::character varying, 'COMPLETED'::character varying, 'REJECTED'::character varying, 'CANCELLED'::character varying])::text[])))
);


--
-- Name: payment_run_item; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.payment_run_item (
    item_id integer NOT NULL,
    run_id integer NOT NULL,
    invoice_id integer NOT NULL,
    vendor_id integer NOT NULL,
    amount numeric(18,2) NOT NULL,
    status character varying(20) DEFAULT 'PENDING'::character varying NOT NULL,
    vendor_bank_id integer,
    payment_id integer,
    utr character varying(50),
    failure_reason character varying(300),
    CONSTRAINT payment_run_item_amount_chk CHECK ((amount > (0)::numeric)),
    CONSTRAINT payment_run_item_status_chk CHECK (((status)::text = ANY ((ARRAY['PENDING'::character varying, 'PAID'::character varying, 'FAILED'::character varying])::text[])))
);


--
-- Name: payment_run_item_item_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.payment_run_item_item_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: payment_run_item_item_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.payment_run_item_item_id_seq OWNED BY ap.payment_run_item.item_id;


--
-- Name: payment_run_run_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.payment_run_run_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: payment_run_run_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.payment_run_run_id_seq OWNED BY ap.payment_run.run_id;


--
-- Name: payment_term; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.payment_term (
    payment_term_id integer NOT NULL,
    term_name character varying(50) NOT NULL,
    due_days smallint DEFAULT 0 NOT NULL,
    discount_percent numeric(5,2) DEFAULT 0 NOT NULL,
    discount_days smallint DEFAULT 0 NOT NULL,
    is_system_default boolean DEFAULT false NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: payment_term_payment_term_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.payment_term_payment_term_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: payment_term_payment_term_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.payment_term_payment_term_id_seq OWNED BY ap.payment_term.payment_term_id;


--
-- Name: purchase_category; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.purchase_category (
    id bigint NOT NULL,
    code character varying(50) NOT NULL,
    name character varying(150) NOT NULL,
    description text,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    department_id bigint NOT NULL
);


--
-- Name: purchase_category_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.purchase_category_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: purchase_category_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.purchase_category_id_seq OWNED BY ap.purchase_category.id;


--
-- Name: purchase_category_tds_mapping; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.purchase_category_tds_mapping (
    id integer NOT NULL,
    purchase_category_id integer NOT NULL,
    tds_payment_nature_id integer NOT NULL,
    is_default boolean DEFAULT false NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: purchase_category_tds_mapping_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.purchase_category_tds_mapping ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.purchase_category_tds_mapping_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: purchase_order; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.purchase_order (
    id bigint NOT NULL,
    po_number character varying(50) NOT NULL,
    pr_id bigint NOT NULL,
    quotation_id bigint,
    vendor_id bigint NOT NULL,
    po_date date DEFAULT CURRENT_DATE NOT NULL,
    expected_delivery_date date,
    delivery_location character varying(255),
    payment_terms text,
    delivery_terms text,
    subtotal numeric(18,2) DEFAULT 0 NOT NULL,
    tax_amount numeric(18,2) DEFAULT 0 NOT NULL,
    total_amount numeric(18,2) DEFAULT 0 NOT NULL,
    status_id bigint NOT NULL,
    created_by character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    payment_term_id integer,
    CONSTRAINT chk_po_subtotal CHECK ((subtotal >= (0)::numeric)),
    CONSTRAINT chk_po_tax CHECK ((tax_amount >= (0)::numeric)),
    CONSTRAINT chk_po_total CHECK ((total_amount >= (0)::numeric))
);


--
-- Name: purchase_order_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.purchase_order_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: purchase_order_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.purchase_order_id_seq OWNED BY ap.purchase_order.id;


--
-- Name: purchase_order_line; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.purchase_order_line (
    id bigint NOT NULL,
    po_id bigint NOT NULL,
    pr_line_id bigint,
    item_name character varying(255) NOT NULL,
    description text,
    quantity numeric(18,4) NOT NULL,
    uom character varying(50),
    unit_price numeric(18,2) DEFAULT 0 NOT NULL,
    tax_rate numeric(8,4) DEFAULT 0 NOT NULL,
    tax_amount numeric(18,2) DEFAULT 0 NOT NULL,
    total_amount numeric(18,2) DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_po_line_quantity CHECK ((quantity > (0)::numeric)),
    CONSTRAINT chk_po_line_tax_amount CHECK ((tax_amount >= (0)::numeric)),
    CONSTRAINT chk_po_line_tax_rate CHECK ((tax_rate >= (0)::numeric)),
    CONSTRAINT chk_po_line_total CHECK ((total_amount >= (0)::numeric)),
    CONSTRAINT chk_po_line_unit_price CHECK ((unit_price >= (0)::numeric))
);


--
-- Name: purchase_order_line_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.purchase_order_line_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: purchase_order_line_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.purchase_order_line_id_seq OWNED BY ap.purchase_order_line.id;


--
-- Name: purchase_requisition; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.purchase_requisition (
    id bigint NOT NULL,
    pr_number character varying(50) NOT NULL,
    department_id bigint NOT NULL,
    purchase_category_id bigint NOT NULL,
    status_id bigint NOT NULL,
    priority character varying(20) DEFAULT 'NORMAL'::character varying NOT NULL,
    required_by date,
    delivery_location character varying(255),
    justification text,
    estimated_total numeric(18,2) DEFAULT 0 NOT NULL,
    selected_vendor_id bigint,
    selected_quotation_id bigint,
    approved_by character varying(100),
    approved_at timestamp with time zone,
    approval_comment text,
    created_by character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    sourcing_type character varying(20),
    selection_reason text,
    CONSTRAINT chk_pr_estimated_total CHECK ((estimated_total >= (0)::numeric)),
    CONSTRAINT chk_pr_priority CHECK (((priority)::text = ANY ((ARRAY['LOW'::character varying, 'NORMAL'::character varying, 'HIGH'::character varying, 'URGENT'::character varying])::text[]))),
    CONSTRAINT chk_pr_sourcing_type CHECK (((sourcing_type IS NULL) OR ((sourcing_type)::text = ANY ((ARRAY['CATALOG'::character varying, 'RFQ'::character varying])::text[]))))
);


--
-- Name: purchase_requisition_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.purchase_requisition_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: purchase_requisition_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.purchase_requisition_id_seq OWNED BY ap.purchase_requisition.id;


--
-- Name: purchase_requisition_line; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.purchase_requisition_line (
    id bigint NOT NULL,
    pr_id bigint NOT NULL,
    item_name character varying(255) NOT NULL,
    description text,
    quantity numeric(18,4) NOT NULL,
    uom character varying(50),
    estimated_unit_price numeric(18,2),
    estimated_amount numeric(18,2),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    is_custom_uom boolean DEFAULT false NOT NULL,
    CONSTRAINT chk_pr_line_estimated_amount CHECK (((estimated_amount IS NULL) OR (estimated_amount >= (0)::numeric))),
    CONSTRAINT chk_pr_line_estimated_price CHECK (((estimated_unit_price IS NULL) OR (estimated_unit_price >= (0)::numeric))),
    CONSTRAINT chk_pr_line_quantity CHECK ((quantity > (0)::numeric))
);


--
-- Name: purchase_requisition_line_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.purchase_requisition_line_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: purchase_requisition_line_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.purchase_requisition_line_id_seq OWNED BY ap.purchase_requisition_line.id;


--
-- Name: quotation; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.quotation (
    id bigint NOT NULL,
    quotation_number character varying(100),
    pr_id bigint NOT NULL,
    vendor_id bigint NOT NULL,
    quotation_date date,
    valid_until date,
    total_amount numeric(18,2),
    file_url text NOT NULL,
    status_id bigint NOT NULL,
    created_by character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    rfq_id bigint,
    delivery_days integer,
    payment_terms character varying(100),
    CONSTRAINT chk_quotation_delivery_days CHECK (((delivery_days IS NULL) OR (delivery_days >= 0))),
    CONSTRAINT chk_quotation_total CHECK (((total_amount IS NULL) OR (total_amount >= (0)::numeric)))
);


--
-- Name: quotation_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.quotation_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: quotation_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.quotation_id_seq OWNED BY ap.quotation.id;


--
-- Name: recurring_occurrence; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.recurring_occurrence (
    occurrence_id integer NOT NULL,
    schedule_id integer NOT NULL,
    period_start date NOT NULL,
    expected_date date NOT NULL,
    expected_amount numeric(18,2) NOT NULL,
    status character varying(20) DEFAULT 'EXPECTED'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    invoice_id integer,
    received_amount numeric(18,2),
    variance_pct numeric(7,2),
    variance_status character varying(10),
    matched_by character varying(100),
    matched_at timestamp with time zone,
    skip_reason character varying(500),
    skipped_by character varying(100),
    CONSTRAINT recurring_occurrence_status_chk CHECK (((status)::text = ANY ((ARRAY['EXPECTED'::character varying, 'RECEIVED'::character varying, 'SKIPPED'::character varying])::text[])))
);


--
-- Name: recurring_occurrence_occurrence_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.recurring_occurrence_occurrence_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: recurring_occurrence_occurrence_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.recurring_occurrence_occurrence_id_seq OWNED BY ap.recurring_occurrence.occurrence_id;


--
-- Name: recurring_schedule; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.recurring_schedule (
    schedule_id integer NOT NULL,
    vendor_id integer NOT NULL,
    name character varying(200) NOT NULL,
    frequency character varying(20) DEFAULT 'MONTHLY'::character varying NOT NULL,
    expected_day smallint DEFAULT 1 NOT NULL,
    expected_amount numeric(18,2) NOT NULL,
    tolerance_pct numeric(5,2) DEFAULT 5 NOT NULL,
    grace_days smallint DEFAULT 5 NOT NULL,
    start_date date NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    fast_track boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    end_date date,
    agreement_id integer,
    department_id integer,
    purchase_category_id integer,
    payment_nature_code character varying(50),
    match_keyword character varying(100),
    notes text,
    created_by character varying(100),
    updated_by character varying(100),
    CONSTRAINT recurring_schedule_day_chk CHECK (((expected_day >= 1) AND (expected_day <= 28))),
    CONSTRAINT recurring_schedule_frequency_chk CHECK (((frequency)::text = ANY ((ARRAY['MONTHLY'::character varying, 'QUARTERLY'::character varying, 'HALF_YEARLY'::character varying, 'YEARLY'::character varying])::text[]))),
    CONSTRAINT recurring_schedule_tolerance_chk CHECK (((tolerance_pct >= (0)::numeric) AND (tolerance_pct <= (100)::numeric)))
);


--
-- Name: recurring_schedule_schedule_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.recurring_schedule_schedule_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: recurring_schedule_schedule_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.recurring_schedule_schedule_id_seq OWNED BY ap.recurring_schedule.schedule_id;


--
-- Name: rfq; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.rfq (
    id bigint NOT NULL,
    rfq_number character varying(50) NOT NULL,
    pr_id bigint NOT NULL,
    status_id bigint NOT NULL,
    created_by character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    due_date date,
    sent_at timestamp with time zone,
    closed_by character varying(100),
    closed_at timestamp with time zone
);


--
-- Name: rfq_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.rfq_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: rfq_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.rfq_id_seq OWNED BY ap.rfq.id;


--
-- Name: rfq_vendor; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.rfq_vendor (
    id bigint NOT NULL,
    rfq_id bigint NOT NULL,
    vendor_id bigint NOT NULL,
    invited_by character varying(100) NOT NULL,
    invited_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: rfq_vendor_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.rfq_vendor_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: rfq_vendor_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.rfq_vendor_id_seq OWNED BY ap.rfq_vendor.id;


--
-- Name: status_master; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.status_master (
    status_id integer NOT NULL,
    module_name character varying(50) NOT NULL,
    status_code character varying(30) NOT NULL,
    status_name character varying(100) NOT NULL,
    display_order smallint DEFAULT 0 NOT NULL
);


--
-- Name: status_master_status_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.status_master_status_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: status_master_status_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.status_master_status_id_seq OWNED BY ap.status_master.status_id;


--
-- Name: system_configuration; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.system_configuration (
    config_key character varying(100) NOT NULL,
    config_value character varying(255) NOT NULL,
    data_type character varying(20) DEFAULT 'STRING'::character varying NOT NULL,
    description character varying(255),
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: tax_rate_rule; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tax_rate_rule (
    tax_rate_rule_id integer NOT NULL,
    tax_rule_id integer NOT NULL,
    rate_percent numeric(7,4) NOT NULL,
    calculation_type character varying(30) DEFAULT 'PERCENTAGE'::character varying NOT NULL,
    fixed_amount numeric(18,2),
    effective_from date NOT NULL,
    effective_to date,
    is_active boolean DEFAULT true NOT NULL,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT tax_rate_effective_dates_chk CHECK (((effective_to IS NULL) OR (effective_to >= effective_from))),
    CONSTRAINT tax_rate_non_negative_chk CHECK ((rate_percent >= (0)::numeric))
);


--
-- Name: tax_rate_rule_tax_rate_rule_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.tax_rate_rule_tax_rate_rule_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tax_rate_rule_tax_rate_rule_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.tax_rate_rule_tax_rate_rule_id_seq OWNED BY ap.tax_rate_rule.tax_rate_rule_id;


--
-- Name: tax_rule; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tax_rule (
    tax_rule_id integer NOT NULL,
    rule_code character varying(100) NOT NULL,
    rule_name character varying(255) NOT NULL,
    tax_type_id integer NOT NULL,
    rule_category character varying(50) NOT NULL,
    description text,
    priority integer DEFAULT 100 NOT NULL,
    effective_from date NOT NULL,
    effective_to date,
    is_active boolean DEFAULT true NOT NULL,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    legal_reference character varying(50),
    threshold_amount numeric(18,2),
    threshold_type character varying(20),
    old_section character varying(20),
    new_section character varying(100),
    tds_deductor_id integer,
    CONSTRAINT tax_rule_effective_dates_chk CHECK (((effective_to IS NULL) OR (effective_to >= effective_from))),
    CONSTRAINT tax_rule_threshold_amount_chk CHECK (((threshold_amount IS NULL) OR (threshold_amount >= (0)::numeric))),
    CONSTRAINT tax_rule_threshold_type_chk CHECK (((threshold_type IS NULL) OR ((threshold_type)::text = ANY ((ARRAY['PER_TRANSACTION'::character varying, 'AGGREGATE_PERIOD'::character varying])::text[]))))
);


--
-- Name: tax_rule_condition; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tax_rule_condition (
    tax_rule_condition_id integer NOT NULL,
    tax_rule_id integer NOT NULL,
    condition_type character varying(50) NOT NULL,
    operator character varying(20) NOT NULL,
    condition_value character varying(500) NOT NULL,
    logical_group integer DEFAULT 1 NOT NULL,
    sequence_no integer DEFAULT 1 NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: tax_rule_condition_tax_rule_condition_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.tax_rule_condition_tax_rule_condition_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tax_rule_condition_tax_rule_condition_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.tax_rule_condition_tax_rule_condition_id_seq OWNED BY ap.tax_rule_condition.tax_rule_condition_id;


--
-- Name: tax_rule_tax_rule_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.tax_rule_tax_rule_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tax_rule_tax_rule_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.tax_rule_tax_rule_id_seq OWNED BY ap.tax_rule.tax_rule_id;


--
-- Name: tax_type; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tax_type (
    tax_type_id integer NOT NULL,
    country_id integer NOT NULL,
    tax_name character varying(100) NOT NULL,
    tax_code character varying(30) NOT NULL,
    is_withholding boolean DEFAULT false NOT NULL,
    is_system_default boolean DEFAULT false NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: tax_type_tax_type_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.tax_type_tax_type_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tax_type_tax_type_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.tax_type_tax_type_id_seq OWNED BY ap.tax_type.tax_type_id;


--
-- Name: tds_challan; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tds_challan (
    challan_id integer NOT NULL,
    challan_serial_no character varying(5) NOT NULL,
    bsr_code character varying(7) NOT NULL,
    deposit_date date NOT NULL,
    cin character varying(25) NOT NULL,
    tax_amount numeric(18,2) NOT NULL,
    total_amount numeric(18,2) NOT NULL,
    status character varying(20) DEFAULT 'CONFIRMED'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    surcharge numeric(18,2) DEFAULT 0 NOT NULL,
    cess numeric(18,2) DEFAULT 0 NOT NULL,
    interest numeric(18,2) DEFAULT 0 NOT NULL,
    fee numeric(18,2) DEFAULT 0 NOT NULL,
    tan character varying(10),
    assessment_year character varying(9),
    minor_head character varying(3),
    section_code character varying(20),
    tax_period date,
    file_name character varying(255),
    file_path character varying(500),
    content_type character varying(100),
    remarks text,
    source character varying(20),
    created_by character varying(100),
    CONSTRAINT tds_challan_amounts_chk CHECK (((tax_amount >= (0)::numeric) AND (total_amount >= (0)::numeric))),
    CONSTRAINT tds_challan_bsr_chk CHECK (((bsr_code)::text ~ '^[0-9]{7}$'::text)),
    CONSTRAINT tds_challan_serial_chk CHECK (((challan_serial_no)::text ~ '^[0-9]{1,5}$'::text)),
    CONSTRAINT tds_challan_status_chk CHECK (((status)::text = 'CONFIRMED'::text))
);


--
-- Name: tds_challan_allocation; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tds_challan_allocation (
    allocation_id integer NOT NULL,
    challan_id integer NOT NULL,
    invoice_id integer NOT NULL,
    allocated_tds_amount numeric(18,2) NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT tds_challan_allocation_amount_chk CHECK ((allocated_tds_amount > (0)::numeric))
);


--
-- Name: tds_challan_allocation_allocation_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.tds_challan_allocation_allocation_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tds_challan_allocation_allocation_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.tds_challan_allocation_allocation_id_seq OWNED BY ap.tds_challan_allocation.allocation_id;


--
-- Name: tds_challan_challan_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.tds_challan_challan_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tds_challan_challan_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.tds_challan_challan_id_seq OWNED BY ap.tds_challan.challan_id;


--
-- Name: tds_deductor; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tds_deductor (
    id integer NOT NULL,
    code character varying(50) NOT NULL,
    name character varying(150) NOT NULL,
    description text,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: tds_deductor_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.tds_deductor_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tds_deductor_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.tds_deductor_id_seq OWNED BY ap.tds_deductor.id;


--
-- Name: tds_payment_nature; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tds_payment_nature (
    id integer NOT NULL,
    code character varying(50) NOT NULL,
    name character varying(150) NOT NULL,
    description text,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: tds_payment_nature_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.tds_payment_nature ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.tds_payment_nature_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: tds_return_filing; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tds_return_filing (
    filing_id integer NOT NULL,
    form_type character varying(5) NOT NULL,
    financial_year character varying(7) NOT NULL,
    quarter smallint NOT NULL,
    acknowledgement_no character varying(30) NOT NULL,
    filing_date date NOT NULL,
    status character varying(20) DEFAULT 'CONFIRMED'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    tan character varying(10),
    is_revision boolean DEFAULT false NOT NULL,
    file_name character varying(255),
    file_path character varying(500),
    content_type character varying(100),
    remarks text,
    source character varying(20),
    created_by character varying(100),
    CONSTRAINT tds_return_filing_form_chk CHECK (((form_type)::text = ANY ((ARRAY['26Q'::character varying, '27Q'::character varying, '24Q'::character varying, '27EQ'::character varying])::text[]))),
    CONSTRAINT tds_return_filing_quarter_chk CHECK (((quarter >= 1) AND (quarter <= 4))),
    CONSTRAINT tds_return_filing_status_chk CHECK (((status)::text = 'CONFIRMED'::text))
);


--
-- Name: tds_return_filing_filing_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.tds_return_filing_filing_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tds_return_filing_filing_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.tds_return_filing_filing_id_seq OWNED BY ap.tds_return_filing.filing_id;


--
-- Name: tds_return_filing_invoice; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.tds_return_filing_invoice (
    id integer NOT NULL,
    filing_id integer NOT NULL,
    invoice_id integer NOT NULL
);


--
-- Name: tds_return_filing_invoice_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.tds_return_filing_invoice_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tds_return_filing_invoice_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.tds_return_filing_invoice_id_seq OWNED BY ap.tds_return_filing_invoice.id;


--
-- Name: ums_role_cache; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.ums_role_cache (
    role_id integer NOT NULL,
    role_name character varying(150),
    raw_payload jsonb,
    source_ts_ms bigint,
    synced_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: ums_role_cache_role_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.ums_role_cache_role_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ums_role_cache_role_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.ums_role_cache_role_id_seq OWNED BY ap.ums_role_cache.role_id;


--
-- Name: ums_user_cache; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.ums_user_cache (
    user_id integer NOT NULL,
    user_uuid uuid NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    raw_payload jsonb,
    source_ts_ms bigint,
    synced_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: ums_user_cache_user_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.ums_user_cache_user_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ums_user_cache_user_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.ums_user_cache_user_id_seq OWNED BY ap.ums_user_cache.user_id;


--
-- Name: unit_of_measure; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.unit_of_measure (
    id integer NOT NULL,
    code character varying(20) NOT NULL,
    name character varying(100) NOT NULL,
    category character varying(30) NOT NULL,
    allows_decimal boolean DEFAULT true NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: unit_of_measure_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.unit_of_measure_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: unit_of_measure_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.unit_of_measure_id_seq OWNED BY ap.unit_of_measure.id;


--
-- Name: vendor; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor (
    vendor_id integer NOT NULL,
    vendor_name character varying(200) NOT NULL,
    vendor_code character varying(30),
    country_id integer NOT NULL,
    payment_term_id integer,
    currency_id integer,
    phone_number character varying(30),
    email character varying(150),
    status_id integer,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT now() NOT NULL,
    pan_number character varying(10),
    msme_registered boolean DEFAULT false NOT NULL,
    udyam_number character varying(19),
    msme_category character varying(10),
    CONSTRAINT vendor_msme_category_chk CHECK (((msme_category IS NULL) OR ((msme_category)::text = ANY ((ARRAY['MICRO'::character varying, 'SMALL'::character varying, 'MEDIUM'::character varying])::text[]))))
);


--
-- Name: vendor_address; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_address (
    vendor_address_id integer NOT NULL,
    vendor_id integer NOT NULL,
    address_type character varying(30) DEFAULT 'REGISTERED'::character varying NOT NULL,
    address_line1 character varying(200) NOT NULL,
    address_line2 character varying(200),
    city character varying(100) NOT NULL,
    state character varying(100),
    postal_code character varying(20),
    country_id integer NOT NULL,
    is_primary boolean DEFAULT false NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: vendor_address_vendor_address_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.vendor_address_vendor_address_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vendor_address_vendor_address_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.vendor_address_vendor_address_id_seq OWNED BY ap.vendor_address.vendor_address_id;


--
-- Name: vendor_agreement; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_agreement (
    agreement_id integer NOT NULL,
    vendor_id integer NOT NULL,
    agreement_type character varying(20) DEFAULT 'OTHER'::character varying NOT NULL,
    reference_no character varying(100),
    title character varying(200) NOT NULL,
    valid_from date NOT NULL,
    valid_to date,
    auto_renew boolean DEFAULT false NOT NULL,
    payment_term_id integer,
    payment_terms_text character varying(500),
    term_days smallint,
    due_basis character varying(20) DEFAULT 'INVOICE_DATE'::character varying NOT NULL,
    status character varying(25) DEFAULT 'PENDING_VERIFICATION'::character varying NOT NULL,
    extracted_payload jsonb,
    extraction_confidence numeric(5,2),
    remarks text,
    uploaded_by character varying(100),
    uploaded_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    verified_by character varying(100),
    verified_at timestamp without time zone,
    verification_remarks text,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT vendor_agreement_due_basis_chk CHECK (((due_basis)::text = ANY ((ARRAY['INVOICE_DATE'::character varying, 'GRN_DATE'::character varying])::text[]))),
    CONSTRAINT vendor_agreement_status_chk CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'PENDING_VERIFICATION'::character varying, 'ACTIVE'::character varying, 'REJECTED'::character varying, 'SUPERSEDED'::character varying])::text[]))),
    CONSTRAINT vendor_agreement_term_days_chk CHECK (((term_days IS NULL) OR ((term_days >= 0) AND (term_days <= 365)))),
    CONSTRAINT vendor_agreement_type_chk CHECK (((agreement_type)::text = ANY ((ARRAY['LEASE'::character varying, 'MSA'::character varying, 'SOW'::character varying, 'SUBSCRIPTION'::character varying, 'RATE_CONTRACT'::character varying, 'OTHER'::character varying])::text[]))),
    CONSTRAINT vendor_agreement_validity_chk CHECK (((valid_to IS NULL) OR (valid_to >= valid_from)))
);


--
-- Name: vendor_agreement_agreement_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.vendor_agreement ALTER COLUMN agreement_id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.vendor_agreement_agreement_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: vendor_agreement_document; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_agreement_document (
    document_id integer NOT NULL,
    agreement_id integer NOT NULL,
    file_name character varying(255) NOT NULL,
    file_path character varying(500) NOT NULL,
    content_type character varying(100),
    file_size integer,
    uploaded_by character varying(100),
    uploaded_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: vendor_agreement_document_document_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.vendor_agreement_document ALTER COLUMN document_id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.vendor_agreement_document_document_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: vendor_bank; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_bank (
    vendor_bank_id integer NOT NULL,
    vendor_id integer NOT NULL,
    bank_name character varying(150) NOT NULL,
    account_holder_name character varying(150) NOT NULL,
    account_number character varying(50),
    iban character varying(50),
    swift_code character varying(20),
    routing_number character varying(20),
    ifsc_code character varying(20),
    is_primary boolean DEFAULT false NOT NULL,
    effective_from date DEFAULT CURRENT_DATE NOT NULL,
    effective_to date,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: vendor_bank_vendor_bank_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.vendor_bank_vendor_bank_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vendor_bank_vendor_bank_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.vendor_bank_vendor_bank_id_seq OWNED BY ap.vendor_bank.vendor_bank_id;


--
-- Name: vendor_bank_verification; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_bank_verification (
    vendor_bank_id integer NOT NULL,
    status character varying(20) DEFAULT 'UNVERIFIED'::character varying NOT NULL,
    approval_status character varying(20) DEFAULT 'PENDING'::character varying NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    changed_by character varying(100),
    method character varying(20),
    name_at_bank character varying(200),
    name_match_score numeric(5,2),
    reference character varying(100),
    message text,
    verified_by character varying(100),
    verified_at timestamp with time zone,
    approved_by character varying(100),
    approved_at timestamp with time zone,
    approval_remarks character varying(500),
    file_name character varying(255),
    file_path character varying(500),
    content_type character varying(100),
    CONSTRAINT vendor_bank_verification_approval_chk CHECK (((approval_status)::text = ANY ((ARRAY['PENDING'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying])::text[]))),
    CONSTRAINT vendor_bank_verification_status_chk CHECK (((status)::text = ANY ((ARRAY['UNVERIFIED'::character varying, 'VERIFIED'::character varying, 'NAME_MISMATCH'::character varying, 'FAILED'::character varying])::text[])))
);


--
-- Name: vendor_category; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_category (
    vendor_category_id integer NOT NULL,
    category_code character varying(50) NOT NULL,
    category_name character varying(150) NOT NULL,
    parent_category_id integer,
    description character varying(500),
    is_active boolean DEFAULT true NOT NULL,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: vendor_category_mapping; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_category_mapping (
    vendor_category_mapping_id integer NOT NULL,
    vendor_id integer NOT NULL,
    department_id bigint NOT NULL,
    purchase_category_id bigint NOT NULL,
    is_primary boolean DEFAULT false NOT NULL,
    pre_screen_status character varying(20) DEFAULT 'PENDING'::character varying NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL,
    business_requirement text,
    purpose_of_onboarding text,
    pre_screen_result_reason text,
    pre_screen_checked_at timestamp without time zone,
    nda_recommended boolean,
    nda_override boolean,
    nda_override_reason text,
    nda_final_required boolean,
    nda_decided_by character varying(100),
    nda_decided_at timestamp without time zone,
    created_by character varying(100),
    updated_by character varying(100),
    CONSTRAINT chk_vendor_engagement_pre_screen_status CHECK (((pre_screen_status)::text = ANY ((ARRAY['PENDING'::character varying, 'PASS'::character varying, 'NEED_INFORMATION'::character varying, 'FAIL'::character varying])::text[])))
);


--
-- Name: vendor_category_mapping_legacy; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_category_mapping_legacy (
    vendor_category_mapping_id integer NOT NULL,
    vendor_id integer NOT NULL,
    vendor_category_id integer NOT NULL,
    is_primary boolean DEFAULT false NOT NULL,
    created_by character varying(100),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_by character varying(100),
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: vendor_category_mapping_legacy_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.vendor_category_mapping_legacy ALTER COLUMN vendor_category_mapping_id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.vendor_category_mapping_legacy_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: vendor_category_mapping_vendor_category_mapping_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.vendor_category_mapping_vendor_category_mapping_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vendor_category_mapping_vendor_category_mapping_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.vendor_category_mapping_vendor_category_mapping_id_seq OWNED BY ap.vendor_category_mapping.vendor_category_mapping_id;


--
-- Name: vendor_category_vendor_category_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.vendor_category ALTER COLUMN vendor_category_id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.vendor_category_vendor_category_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: vendor_nda; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_nda (
    nda_id bigint NOT NULL,
    vendor_id integer NOT NULL,
    nda_required boolean DEFAULT true NOT NULL,
    nda_status_id integer NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL,
    pr_id bigint,
    department_id bigint,
    purchase_category_id bigint,
    template_id bigint,
    template_version character varying(20),
    document_key character varying(500),
    signed_document_key character varying(500),
    recipient_email character varying(150),
    valid_from date,
    valid_until date,
    sent_at timestamp without time zone,
    signed_at timestamp without time zone,
    completed_at timestamp without time zone,
    created_by character varying(100),
    updated_by character varying(100),
    content_version integer DEFAULT 1 NOT NULL,
    content_updated_at timestamp without time zone,
    content_updated_by character varying(100),
    content text,
    signed_document_version integer
);


--
-- Name: vendor_nda_nda_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.vendor_nda_nda_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vendor_nda_nda_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.vendor_nda_nda_id_seq OWNED BY ap.vendor_nda.nda_id;


--
-- Name: vendor_note; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_note (
    note_id integer NOT NULL,
    note_type character varying(20) NOT NULL,
    vendor_id integer NOT NULL,
    note_number character varying(60) NOT NULL,
    note_date date NOT NULL,
    reason text NOT NULL,
    taxable_value numeric(18,2) NOT NULL,
    cgst numeric(18,2) DEFAULT 0 NOT NULL,
    sgst numeric(18,2) DEFAULT 0 NOT NULL,
    igst numeric(18,2) DEFAULT 0 NOT NULL,
    total_amount numeric(18,2) NOT NULL,
    status character varying(20) DEFAULT 'OPEN'::character varying NOT NULL,
    tds_adjusted numeric(18,2) DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    reference_invoice_id integer,
    applied_invoice_id integer,
    tds_note character varying(300),
    itc_period date,
    file_name character varying(255),
    file_path character varying(500),
    content_type character varying(100),
    created_by character varying(100),
    applied_by character varying(100),
    applied_at timestamp with time zone,
    cancelled_by character varying(100),
    cancel_reason character varying(500),
    CONSTRAINT vendor_note_amount_chk CHECK ((total_amount > (0)::numeric)),
    CONSTRAINT vendor_note_status_chk CHECK (((status)::text = ANY ((ARRAY['OPEN'::character varying, 'APPLIED'::character varying, 'CANCELLED'::character varying])::text[]))),
    CONSTRAINT vendor_note_type_chk CHECK (((note_type)::text = ANY ((ARRAY['CREDIT_NOTE'::character varying, 'DEBIT_NOTE'::character varying])::text[])))
);


--
-- Name: vendor_note_note_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.vendor_note_note_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vendor_note_note_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.vendor_note_note_id_seq OWNED BY ap.vendor_note.note_id;


--
-- Name: vendor_onboarding_request; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_onboarding_request (
    id bigint NOT NULL,
    pr_id bigint NOT NULL,
    department_id bigint NOT NULL,
    purchase_category_id bigint NOT NULL,
    status_id integer NOT NULL,
    created_by character varying(100) NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL,
    business_requirement text,
    purpose_of_onboarding text,
    requested_vendor_name character varying(200),
    requested_vendor_email character varying(150),
    vendor_id integer,
    engagement_id integer,
    assigned_to character varying(100),
    closed_at timestamp without time zone,
    updated_by character varying(100)
);


--
-- Name: vendor_onboarding_request_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.vendor_onboarding_request_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vendor_onboarding_request_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.vendor_onboarding_request_id_seq OWNED BY ap.vendor_onboarding_request.id;


--
-- Name: vendor_screening_rule; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_screening_rule (
    id bigint NOT NULL,
    name character varying(150) NOT NULL,
    requires_nda boolean DEFAULT false NOT NULL,
    is_default boolean DEFAULT false NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    department_id bigint,
    purchase_category_id bigint,
    description text,
    created_by character varying(100),
    updated_by character varying(100)
);


--
-- Name: vendor_screening_rule_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.vendor_screening_rule_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vendor_screening_rule_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.vendor_screening_rule_id_seq OWNED BY ap.vendor_screening_rule.id;


--
-- Name: vendor_tax; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_tax (
    vendor_tax_id integer NOT NULL,
    registration_type character varying(30) NOT NULL,
    registration_number character varying(50) NOT NULL,
    is_verified boolean DEFAULT false NOT NULL,
    verified_at timestamp without time zone,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    vendor_address_id integer NOT NULL
);


--
-- Name: vendor_tax_vendor_tax_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.vendor_tax_vendor_tax_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vendor_tax_vendor_tax_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.vendor_tax_vendor_tax_id_seq OWNED BY ap.vendor_tax.vendor_tax_id;


--
-- Name: vendor_tds_profile; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.vendor_tds_profile (
    id integer NOT NULL,
    vendor_id integer NOT NULL,
    entity_type character varying(50),
    residency_type character varying(30) DEFAULT 'RESIDENT'::character varying NOT NULL,
    pan_status character varying(30) DEFAULT 'VALID'::character varying NOT NULL,
    lower_deduction_available boolean DEFAULT false NOT NULL,
    certificate_number character varying(100),
    certificate_rate numeric(7,4),
    certificate_valid_from date,
    certificate_valid_to date,
    tds_exemption_flag boolean DEFAULT false NOT NULL,
    exemption_reason character varying(500),
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT vendor_tds_certificate_dates_chk CHECK (((certificate_valid_to IS NULL) OR (certificate_valid_from IS NULL) OR (certificate_valid_to >= certificate_valid_from))),
    CONSTRAINT vendor_tds_certificate_rate_chk CHECK (((certificate_rate IS NULL) OR (certificate_rate >= (0)::numeric)))
);


--
-- Name: vendor_tds_profile_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

ALTER TABLE ap.vendor_tds_profile ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME ap.vendor_tds_profile_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: vendor_vendor_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.vendor_vendor_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vendor_vendor_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.vendor_vendor_id_seq OWNED BY ap.vendor.vendor_id;


--
-- Name: work_assignment_rule; Type: TABLE; Schema: ap; Owner: -
--

CREATE TABLE ap.work_assignment_rule (
    rule_id integer NOT NULL,
    scope character varying(20) NOT NULL,
    assignee_user_id character varying(100) NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    vendor_id integer,
    department_id integer,
    created_by character varying(100),
    updated_by character varying(100),
    CONSTRAINT work_assignment_rule_scope_chk CHECK (((scope)::text = ANY ((ARRAY['VENDOR'::character varying, 'DEPARTMENT'::character varying])::text[]))),
    CONSTRAINT work_assignment_rule_target_chk CHECK (((((scope)::text = 'VENDOR'::text) AND (vendor_id IS NOT NULL)) OR (((scope)::text = 'DEPARTMENT'::text) AND (department_id IS NOT NULL))))
);


--
-- Name: work_assignment_rule_rule_id_seq; Type: SEQUENCE; Schema: ap; Owner: -
--

CREATE SEQUENCE ap.work_assignment_rule_rule_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: work_assignment_rule_rule_id_seq; Type: SEQUENCE OWNED BY; Schema: ap; Owner: -
--

ALTER SEQUENCE ap.work_assignment_rule_rule_id_seq OWNED BY ap.work_assignment_rule.rule_id;


--
-- Name: accounting_export export_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.accounting_export ALTER COLUMN export_id SET DEFAULT nextval('ap.accounting_export_export_id_seq'::regclass);


--
-- Name: accounting_export_item item_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.accounting_export_item ALTER COLUMN item_id SET DEFAULT nextval('ap.accounting_export_item_item_id_seq'::regclass);


--
-- Name: approval_policy id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approval_policy ALTER COLUMN id SET DEFAULT nextval('ap.approval_policy_id_seq'::regclass);


--
-- Name: approval_policy_level id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approval_policy_level ALTER COLUMN id SET DEFAULT nextval('ap.approval_policy_level_id_seq'::regclass);


--
-- Name: approver_directory id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approver_directory ALTER COLUMN id SET DEFAULT nextval('ap.approver_directory_id_seq'::regclass);


--
-- Name: audit_log audit_log_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.audit_log ALTER COLUMN audit_log_id SET DEFAULT nextval('ap.audit_log_audit_log_id_seq'::regclass);


--
-- Name: bulk_import_job job_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.bulk_import_job ALTER COLUMN job_id SET DEFAULT nextval('ap.bulk_import_job_job_id_seq'::regclass);


--
-- Name: bulk_import_row row_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.bulk_import_row ALTER COLUMN row_id SET DEFAULT nextval('ap.bulk_import_row_row_id_seq'::regclass);


--
-- Name: cdc_failure_log id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.cdc_failure_log ALTER COLUMN id SET DEFAULT nextval('ap.cdc_failure_log_id_seq'::regclass);


--
-- Name: country country_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.country ALTER COLUMN country_id SET DEFAULT nextval('ap.country_country_id_seq'::regclass);


--
-- Name: currency currency_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.currency ALTER COLUMN currency_id SET DEFAULT nextval('ap.currency_currency_id_seq'::regclass);


--
-- Name: department id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department ALTER COLUMN id SET DEFAULT nextval('ap.department_id_seq'::regclass);


--
-- Name: department_approver id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department_approver ALTER COLUMN id SET DEFAULT nextval('ap.department_approver_id_seq'::regclass);


--
-- Name: goods_receipt grn_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.goods_receipt ALTER COLUMN grn_id SET DEFAULT nextval('ap.goods_receipt_grn_id_seq'::regclass);


--
-- Name: goods_receipt_line grn_line_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.goods_receipt_line ALTER COLUMN grn_line_id SET DEFAULT nextval('ap.goods_receipt_line_grn_line_id_seq'::regclass);


--
-- Name: gstr2b_entry entry_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_entry ALTER COLUMN entry_id SET DEFAULT nextval('ap.gstr2b_entry_entry_id_seq'::regclass);


--
-- Name: gstr2b_import import_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_import ALTER COLUMN import_id SET DEFAULT nextval('ap.gstr2b_import_import_id_seq'::regclass);


--
-- Name: gstr2b_review review_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_review ALTER COLUMN review_id SET DEFAULT nextval('ap.gstr2b_review_review_id_seq'::regclass);


--
-- Name: gstr3b_filing filing_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr3b_filing ALTER COLUMN filing_id SET DEFAULT nextval('ap.gstr3b_filing_filing_id_seq'::regclass);


--
-- Name: inbound_document inbound_document_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.inbound_document ALTER COLUMN inbound_document_id SET DEFAULT nextval('ap.inbound_document_inbound_document_id_seq'::regclass);


--
-- Name: invoice invoice_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice ALTER COLUMN invoice_id SET DEFAULT nextval('ap.invoice_invoice_id_seq'::regclass);


--
-- Name: invoice_approval invoice_approval_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval ALTER COLUMN invoice_approval_id SET DEFAULT nextval('ap.invoice_approval_invoice_approval_id_seq1'::regclass);


--
-- Name: invoice_approval_legacy invoice_approval_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_legacy ALTER COLUMN invoice_approval_id SET DEFAULT nextval('ap.invoice_approval_invoice_approval_id_seq'::regclass);


--
-- Name: invoice_approval_step id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_step ALTER COLUMN id SET DEFAULT nextval('ap.invoice_approval_step_id_seq'::regclass);


--
-- Name: invoice_approval_step_approver id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_step_approver ALTER COLUMN id SET DEFAULT nextval('ap.invoice_approval_step_approver_id_seq'::regclass);


--
-- Name: invoice_attachment invoice_attachment_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_attachment ALTER COLUMN invoice_attachment_id SET DEFAULT nextval('ap.invoice_attachment_invoice_attachment_id_seq'::regclass);


--
-- Name: invoice_issue invoice_issue_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_issue ALTER COLUMN invoice_issue_id SET DEFAULT nextval('ap.invoice_issue_invoice_issue_id_seq'::regclass);


--
-- Name: invoice_line invoice_line_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_line ALTER COLUMN invoice_line_id SET DEFAULT nextval('ap.invoice_line_invoice_line_id_seq'::regclass);


--
-- Name: invoice_upload_batch batch_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_upload_batch ALTER COLUMN batch_id SET DEFAULT nextval('ap.invoice_upload_batch_batch_id_seq'::regclass);


--
-- Name: invoice_upload_batch_item item_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_upload_batch_item ALTER COLUMN item_id SET DEFAULT nextval('ap.invoice_upload_batch_item_item_id_seq'::regclass);


--
-- Name: itc_claim_allocation allocation_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.itc_claim_allocation ALTER COLUMN allocation_id SET DEFAULT nextval('ap.itc_claim_allocation_allocation_id_seq'::regclass);


--
-- Name: nda_template id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.nda_template ALTER COLUMN id SET DEFAULT nextval('ap.nda_template_id_seq'::regclass);


--
-- Name: notification id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.notification ALTER COLUMN id SET DEFAULT nextval('ap.notification_id_seq'::regclass);


--
-- Name: payment payment_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment ALTER COLUMN payment_id SET DEFAULT nextval('ap.payment_payment_id_seq'::regclass);


--
-- Name: payment_invoice payment_invoice_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_invoice ALTER COLUMN payment_invoice_id SET DEFAULT nextval('ap.payment_invoice_payment_invoice_id_seq'::regclass);


--
-- Name: payment_run run_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_run ALTER COLUMN run_id SET DEFAULT nextval('ap.payment_run_run_id_seq'::regclass);


--
-- Name: payment_run_item item_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_run_item ALTER COLUMN item_id SET DEFAULT nextval('ap.payment_run_item_item_id_seq'::regclass);


--
-- Name: payment_term payment_term_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_term ALTER COLUMN payment_term_id SET DEFAULT nextval('ap.payment_term_payment_term_id_seq'::regclass);


--
-- Name: purchase_category id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_category ALTER COLUMN id SET DEFAULT nextval('ap.purchase_category_id_seq'::regclass);


--
-- Name: purchase_order id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order ALTER COLUMN id SET DEFAULT nextval('ap.purchase_order_id_seq'::regclass);


--
-- Name: purchase_order_line id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order_line ALTER COLUMN id SET DEFAULT nextval('ap.purchase_order_line_id_seq'::regclass);


--
-- Name: purchase_requisition id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition ALTER COLUMN id SET DEFAULT nextval('ap.purchase_requisition_id_seq'::regclass);


--
-- Name: purchase_requisition_line id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition_line ALTER COLUMN id SET DEFAULT nextval('ap.purchase_requisition_line_id_seq'::regclass);


--
-- Name: quotation id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.quotation ALTER COLUMN id SET DEFAULT nextval('ap.quotation_id_seq'::regclass);


--
-- Name: recurring_occurrence occurrence_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_occurrence ALTER COLUMN occurrence_id SET DEFAULT nextval('ap.recurring_occurrence_occurrence_id_seq'::regclass);


--
-- Name: recurring_schedule schedule_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_schedule ALTER COLUMN schedule_id SET DEFAULT nextval('ap.recurring_schedule_schedule_id_seq'::regclass);


--
-- Name: rfq id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq ALTER COLUMN id SET DEFAULT nextval('ap.rfq_id_seq'::regclass);


--
-- Name: rfq_vendor id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq_vendor ALTER COLUMN id SET DEFAULT nextval('ap.rfq_vendor_id_seq'::regclass);


--
-- Name: status_master status_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.status_master ALTER COLUMN status_id SET DEFAULT nextval('ap.status_master_status_id_seq'::regclass);


--
-- Name: tax_rate_rule tax_rate_rule_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rate_rule ALTER COLUMN tax_rate_rule_id SET DEFAULT nextval('ap.tax_rate_rule_tax_rate_rule_id_seq'::regclass);


--
-- Name: tax_rule tax_rule_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rule ALTER COLUMN tax_rule_id SET DEFAULT nextval('ap.tax_rule_tax_rule_id_seq'::regclass);


--
-- Name: tax_rule_condition tax_rule_condition_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rule_condition ALTER COLUMN tax_rule_condition_id SET DEFAULT nextval('ap.tax_rule_condition_tax_rule_condition_id_seq'::regclass);


--
-- Name: tax_type tax_type_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_type ALTER COLUMN tax_type_id SET DEFAULT nextval('ap.tax_type_tax_type_id_seq'::regclass);


--
-- Name: tds_challan challan_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_challan ALTER COLUMN challan_id SET DEFAULT nextval('ap.tds_challan_challan_id_seq'::regclass);


--
-- Name: tds_challan_allocation allocation_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_challan_allocation ALTER COLUMN allocation_id SET DEFAULT nextval('ap.tds_challan_allocation_allocation_id_seq'::regclass);


--
-- Name: tds_deductor id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_deductor ALTER COLUMN id SET DEFAULT nextval('ap.tds_deductor_id_seq'::regclass);


--
-- Name: tds_return_filing filing_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_return_filing ALTER COLUMN filing_id SET DEFAULT nextval('ap.tds_return_filing_filing_id_seq'::regclass);


--
-- Name: tds_return_filing_invoice id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_return_filing_invoice ALTER COLUMN id SET DEFAULT nextval('ap.tds_return_filing_invoice_id_seq'::regclass);


--
-- Name: ums_role_cache role_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.ums_role_cache ALTER COLUMN role_id SET DEFAULT nextval('ap.ums_role_cache_role_id_seq'::regclass);


--
-- Name: ums_user_cache user_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.ums_user_cache ALTER COLUMN user_id SET DEFAULT nextval('ap.ums_user_cache_user_id_seq'::regclass);


--
-- Name: unit_of_measure id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.unit_of_measure ALTER COLUMN id SET DEFAULT nextval('ap.unit_of_measure_id_seq'::regclass);


--
-- Name: vendor vendor_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor ALTER COLUMN vendor_id SET DEFAULT nextval('ap.vendor_vendor_id_seq'::regclass);


--
-- Name: vendor_address vendor_address_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_address ALTER COLUMN vendor_address_id SET DEFAULT nextval('ap.vendor_address_vendor_address_id_seq'::regclass);


--
-- Name: vendor_bank vendor_bank_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_bank ALTER COLUMN vendor_bank_id SET DEFAULT nextval('ap.vendor_bank_vendor_bank_id_seq'::regclass);


--
-- Name: vendor_category_mapping vendor_category_mapping_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping ALTER COLUMN vendor_category_mapping_id SET DEFAULT nextval('ap.vendor_category_mapping_vendor_category_mapping_id_seq'::regclass);


--
-- Name: vendor_nda nda_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_nda ALTER COLUMN nda_id SET DEFAULT nextval('ap.vendor_nda_nda_id_seq'::regclass);


--
-- Name: vendor_note note_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_note ALTER COLUMN note_id SET DEFAULT nextval('ap.vendor_note_note_id_seq'::regclass);


--
-- Name: vendor_onboarding_request id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_onboarding_request ALTER COLUMN id SET DEFAULT nextval('ap.vendor_onboarding_request_id_seq'::regclass);


--
-- Name: vendor_screening_rule id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_screening_rule ALTER COLUMN id SET DEFAULT nextval('ap.vendor_screening_rule_id_seq'::regclass);


--
-- Name: vendor_tax vendor_tax_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_tax ALTER COLUMN vendor_tax_id SET DEFAULT nextval('ap.vendor_tax_vendor_tax_id_seq'::regclass);


--
-- Name: work_assignment_rule rule_id; Type: DEFAULT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.work_assignment_rule ALTER COLUMN rule_id SET DEFAULT nextval('ap.work_assignment_rule_rule_id_seq'::regclass);


--
-- Name: accounting_export_item accounting_export_item_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.accounting_export_item
    ADD CONSTRAINT accounting_export_item_pkey PRIMARY KEY (item_id);


--
-- Name: accounting_export accounting_export_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.accounting_export
    ADD CONSTRAINT accounting_export_pkey PRIMARY KEY (export_id);


--
-- Name: approval_policy_level approval_policy_level_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approval_policy_level
    ADD CONSTRAINT approval_policy_level_pkey PRIMARY KEY (id);


--
-- Name: approval_policy_level approval_policy_level_policy_id_level_number_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approval_policy_level
    ADD CONSTRAINT approval_policy_level_policy_id_level_number_key UNIQUE (approval_policy_id, level_number);


--
-- Name: approval_policy approval_policy_name_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approval_policy
    ADD CONSTRAINT approval_policy_name_key UNIQUE (name);


--
-- Name: approval_policy approval_policy_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approval_policy
    ADD CONSTRAINT approval_policy_pkey PRIMARY KEY (id);


--
-- Name: approver_directory approver_directory_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approver_directory
    ADD CONSTRAINT approver_directory_pkey PRIMARY KEY (id);


--
-- Name: approver_directory_role approver_directory_role_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approver_directory_role
    ADD CONSTRAINT approver_directory_role_pkey PRIMARY KEY (id);


--
-- Name: approver_directory_role approver_directory_role_user_role_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approver_directory_role
    ADD CONSTRAINT approver_directory_role_user_role_key UNIQUE (user_uuid, role_id);


--
-- Name: approver_directory approver_directory_user_uuid_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approver_directory
    ADD CONSTRAINT approver_directory_user_uuid_key UNIQUE (user_uuid);


--
-- Name: audit_log audit_log_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.audit_log
    ADD CONSTRAINT audit_log_pkey PRIMARY KEY (audit_log_id);


--
-- Name: bulk_import_job bulk_import_job_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.bulk_import_job
    ADD CONSTRAINT bulk_import_job_pkey PRIMARY KEY (job_id);


--
-- Name: bulk_import_row bulk_import_row_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.bulk_import_row
    ADD CONSTRAINT bulk_import_row_pkey PRIMARY KEY (row_id);


--
-- Name: cdc_failure_log cdc_failure_log_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.cdc_failure_log
    ADD CONSTRAINT cdc_failure_log_pkey PRIMARY KEY (id);


--
-- Name: country country_country_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.country
    ADD CONSTRAINT country_country_code_key UNIQUE (country_code);


--
-- Name: country country_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.country
    ADD CONSTRAINT country_pkey PRIMARY KEY (country_id);


--
-- Name: currency currency_currency_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.currency
    ADD CONSTRAINT currency_currency_code_key UNIQUE (currency_code);


--
-- Name: currency currency_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.currency
    ADD CONSTRAINT currency_pkey PRIMARY KEY (currency_id);


--
-- Name: department_approver department_approver_department_id_user_uuid_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department_approver
    ADD CONSTRAINT department_approver_department_id_user_uuid_key UNIQUE (department_id, user_uuid);


--
-- Name: department_approver department_approver_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department_approver
    ADD CONSTRAINT department_approver_pkey PRIMARY KEY (id);


--
-- Name: department department_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department
    ADD CONSTRAINT department_code_key UNIQUE (code);


--
-- Name: department department_name_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department
    ADD CONSTRAINT department_name_key UNIQUE (name);


--
-- Name: department department_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department
    ADD CONSTRAINT department_pkey PRIMARY KEY (id);


--
-- Name: department_purchase_category department_purchase_category_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department_purchase_category
    ADD CONSTRAINT department_purchase_category_pkey PRIMARY KEY (department_id, purchase_category_id);


--
-- Name: eos_department_cache eos_department_cache_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.eos_department_cache
    ADD CONSTRAINT eos_department_cache_pkey PRIMARY KEY (department_uuid);


--
-- Name: eos_employee_cache eos_employee_cache_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.eos_employee_cache
    ADD CONSTRAINT eos_employee_cache_pkey PRIMARY KEY (employee_uuid);


--
-- Name: goods_receipt_line goods_receipt_line_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.goods_receipt_line
    ADD CONSTRAINT goods_receipt_line_pkey PRIMARY KEY (grn_line_id);


--
-- Name: goods_receipt goods_receipt_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.goods_receipt
    ADD CONSTRAINT goods_receipt_pkey PRIMARY KEY (grn_id);


--
-- Name: gstr2b_entry gstr2b_entry_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_entry
    ADD CONSTRAINT gstr2b_entry_pkey PRIMARY KEY (entry_id);


--
-- Name: gstr2b_import gstr2b_import_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_import
    ADD CONSTRAINT gstr2b_import_pkey PRIMARY KEY (import_id);


--
-- Name: gstr2b_review gstr2b_review_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_review
    ADD CONSTRAINT gstr2b_review_pkey PRIMARY KEY (review_id);


--
-- Name: gstr3b_filing gstr3b_filing_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr3b_filing
    ADD CONSTRAINT gstr3b_filing_pkey PRIMARY KEY (filing_id);


--
-- Name: inbound_document inbound_document_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.inbound_document
    ADD CONSTRAINT inbound_document_pkey PRIMARY KEY (inbound_document_id);


--
-- Name: invoice_approval_legacy invoice_approval_legacy_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_legacy
    ADD CONSTRAINT invoice_approval_legacy_pkey PRIMARY KEY (invoice_approval_id);


--
-- Name: invoice_approval invoice_approval_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval
    ADD CONSTRAINT invoice_approval_pkey PRIMARY KEY (invoice_approval_id);


--
-- Name: invoice_approval_step invoice_approval_step_approval_id_level_number_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_step
    ADD CONSTRAINT invoice_approval_step_approval_id_level_number_key UNIQUE (invoice_approval_id, level_number);


--
-- Name: invoice_approval_step_approver invoice_approval_step_approver_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_step_approver
    ADD CONSTRAINT invoice_approval_step_approver_pkey PRIMARY KEY (id);


--
-- Name: invoice_approval_step_approver invoice_approval_step_approver_step_id_user_uuid_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_step_approver
    ADD CONSTRAINT invoice_approval_step_approver_step_id_user_uuid_key UNIQUE (approval_step_id, user_uuid);


--
-- Name: invoice_approval_step invoice_approval_step_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_step
    ADD CONSTRAINT invoice_approval_step_pkey PRIMARY KEY (id);


--
-- Name: invoice_assignment invoice_assignment_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_assignment
    ADD CONSTRAINT invoice_assignment_pkey PRIMARY KEY (invoice_id);


--
-- Name: invoice_attachment invoice_attachment_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_attachment
    ADD CONSTRAINT invoice_attachment_pkey PRIMARY KEY (invoice_attachment_id);


--
-- Name: invoice_gst invoice_gst_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_gst
    ADD CONSTRAINT invoice_gst_pkey PRIMARY KEY (invoice_id);


--
-- Name: invoice_issue invoice_issue_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_issue
    ADD CONSTRAINT invoice_issue_pkey PRIMARY KEY (invoice_issue_id);


--
-- Name: invoice_line invoice_line_invoice_id_line_number_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_line
    ADD CONSTRAINT invoice_line_invoice_id_line_number_key UNIQUE (invoice_id, line_number);


--
-- Name: invoice_line invoice_line_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_line
    ADD CONSTRAINT invoice_line_pkey PRIMARY KEY (invoice_line_id);


--
-- Name: invoice_payment_term invoice_payment_term_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_payment_term
    ADD CONSTRAINT invoice_payment_term_pkey PRIMARY KEY (invoice_id);


--
-- Name: invoice invoice_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_pkey PRIMARY KEY (invoice_id);


--
-- Name: invoice_tds_document invoice_tds_document_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds_document
    ADD CONSTRAINT invoice_tds_document_pkey PRIMARY KEY (id);


--
-- Name: invoice_tds invoice_tds_invoice_unique; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds
    ADD CONSTRAINT invoice_tds_invoice_unique UNIQUE (invoice_id);


--
-- Name: invoice_tds invoice_tds_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds
    ADD CONSTRAINT invoice_tds_pkey PRIMARY KEY (id);


--
-- Name: invoice_tds_tracking invoice_tds_tracking_invoice_unique; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds_tracking
    ADD CONSTRAINT invoice_tds_tracking_invoice_unique UNIQUE (invoice_id);


--
-- Name: invoice_tds_tracking invoice_tds_tracking_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds_tracking
    ADD CONSTRAINT invoice_tds_tracking_pkey PRIMARY KEY (id);


--
-- Name: invoice_upload_batch_item invoice_upload_batch_item_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_upload_batch_item
    ADD CONSTRAINT invoice_upload_batch_item_pkey PRIMARY KEY (item_id);


--
-- Name: invoice_upload_batch invoice_upload_batch_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_upload_batch
    ADD CONSTRAINT invoice_upload_batch_pkey PRIMARY KEY (batch_id);


--
-- Name: invoice invoice_vendor_id_invoice_number_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_vendor_id_invoice_number_key UNIQUE (vendor_id, invoice_number);


--
-- Name: itc_claim_allocation itc_claim_allocation_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.itc_claim_allocation
    ADD CONSTRAINT itc_claim_allocation_pkey PRIMARY KEY (allocation_id);


--
-- Name: nda_template nda_template_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.nda_template
    ADD CONSTRAINT nda_template_code_key UNIQUE (code);


--
-- Name: nda_template nda_template_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.nda_template
    ADD CONSTRAINT nda_template_pkey PRIMARY KEY (id);


--
-- Name: notification notification_dedupe_key_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.notification
    ADD CONSTRAINT notification_dedupe_key_key UNIQUE (dedupe_key);


--
-- Name: notification notification_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.notification
    ADD CONSTRAINT notification_pkey PRIMARY KEY (id);


--
-- Name: payment_document payment_document_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_document
    ADD CONSTRAINT payment_document_pkey PRIMARY KEY (payment_document_id);


--
-- Name: payment_invoice payment_invoice_payment_id_invoice_id_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_invoice
    ADD CONSTRAINT payment_invoice_payment_id_invoice_id_key UNIQUE (payment_id, invoice_id);


--
-- Name: payment_invoice payment_invoice_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_invoice
    ADD CONSTRAINT payment_invoice_pkey PRIMARY KEY (payment_invoice_id);


--
-- Name: payment payment_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment
    ADD CONSTRAINT payment_pkey PRIMARY KEY (payment_id);


--
-- Name: payment_run_item payment_run_item_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_run_item
    ADD CONSTRAINT payment_run_item_pkey PRIMARY KEY (item_id);


--
-- Name: payment_run payment_run_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_run
    ADD CONSTRAINT payment_run_pkey PRIMARY KEY (run_id);


--
-- Name: payment_term payment_term_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_term
    ADD CONSTRAINT payment_term_pkey PRIMARY KEY (payment_term_id);


--
-- Name: payment_term payment_term_term_name_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_term
    ADD CONSTRAINT payment_term_term_name_key UNIQUE (term_name);


--
-- Name: purchase_category purchase_category_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_category
    ADD CONSTRAINT purchase_category_code_key UNIQUE (code);


--
-- Name: purchase_category purchase_category_name_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_category
    ADD CONSTRAINT purchase_category_name_key UNIQUE (name);


--
-- Name: purchase_category purchase_category_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_category
    ADD CONSTRAINT purchase_category_pkey PRIMARY KEY (id);


--
-- Name: purchase_category_tds_mapping purchase_category_tds_mapping_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_category_tds_mapping
    ADD CONSTRAINT purchase_category_tds_mapping_pkey PRIMARY KEY (id);


--
-- Name: purchase_category_tds_mapping purchase_category_tds_mapping_unique; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_category_tds_mapping
    ADD CONSTRAINT purchase_category_tds_mapping_unique UNIQUE (purchase_category_id, tds_payment_nature_id);


--
-- Name: purchase_order_line purchase_order_line_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order_line
    ADD CONSTRAINT purchase_order_line_pkey PRIMARY KEY (id);


--
-- Name: purchase_order purchase_order_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order
    ADD CONSTRAINT purchase_order_pkey PRIMARY KEY (id);


--
-- Name: purchase_order purchase_order_po_number_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order
    ADD CONSTRAINT purchase_order_po_number_key UNIQUE (po_number);


--
-- Name: purchase_requisition_line purchase_requisition_line_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition_line
    ADD CONSTRAINT purchase_requisition_line_pkey PRIMARY KEY (id);


--
-- Name: purchase_requisition purchase_requisition_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition
    ADD CONSTRAINT purchase_requisition_pkey PRIMARY KEY (id);


--
-- Name: purchase_requisition purchase_requisition_pr_number_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition
    ADD CONSTRAINT purchase_requisition_pr_number_key UNIQUE (pr_number);


--
-- Name: quotation quotation_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.quotation
    ADD CONSTRAINT quotation_pkey PRIMARY KEY (id);


--
-- Name: recurring_occurrence recurring_occurrence_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_occurrence
    ADD CONSTRAINT recurring_occurrence_pkey PRIMARY KEY (occurrence_id);


--
-- Name: recurring_schedule recurring_schedule_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_schedule
    ADD CONSTRAINT recurring_schedule_pkey PRIMARY KEY (schedule_id);


--
-- Name: rfq rfq_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq
    ADD CONSTRAINT rfq_pkey PRIMARY KEY (id);


--
-- Name: rfq rfq_rfq_number_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq
    ADD CONSTRAINT rfq_rfq_number_key UNIQUE (rfq_number);


--
-- Name: rfq_vendor rfq_vendor_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq_vendor
    ADD CONSTRAINT rfq_vendor_pkey PRIMARY KEY (id);


--
-- Name: rfq_vendor rfq_vendor_rfq_id_vendor_id_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq_vendor
    ADD CONSTRAINT rfq_vendor_rfq_id_vendor_id_key UNIQUE (rfq_id, vendor_id);


--
-- Name: status_master status_master_module_name_status_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.status_master
    ADD CONSTRAINT status_master_module_name_status_code_key UNIQUE (module_name, status_code);


--
-- Name: status_master status_master_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.status_master
    ADD CONSTRAINT status_master_pkey PRIMARY KEY (status_id);


--
-- Name: system_configuration system_configuration_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.system_configuration
    ADD CONSTRAINT system_configuration_pkey PRIMARY KEY (config_key);


--
-- Name: tax_rate_rule tax_rate_rule_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rate_rule
    ADD CONSTRAINT tax_rate_rule_pkey PRIMARY KEY (tax_rate_rule_id);


--
-- Name: tax_rule_condition tax_rule_condition_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rule_condition
    ADD CONSTRAINT tax_rule_condition_pkey PRIMARY KEY (tax_rule_condition_id);


--
-- Name: tax_rule tax_rule_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rule
    ADD CONSTRAINT tax_rule_pkey PRIMARY KEY (tax_rule_id);


--
-- Name: tax_rule tax_rule_rule_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rule
    ADD CONSTRAINT tax_rule_rule_code_key UNIQUE (rule_code);


--
-- Name: tax_type tax_type_country_id_tax_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_type
    ADD CONSTRAINT tax_type_country_id_tax_code_key UNIQUE (country_id, tax_code);


--
-- Name: tax_type tax_type_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_type
    ADD CONSTRAINT tax_type_pkey PRIMARY KEY (tax_type_id);


--
-- Name: tds_challan_allocation tds_challan_allocation_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_challan_allocation
    ADD CONSTRAINT tds_challan_allocation_pkey PRIMARY KEY (allocation_id);


--
-- Name: tds_challan tds_challan_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_challan
    ADD CONSTRAINT tds_challan_pkey PRIMARY KEY (challan_id);


--
-- Name: tds_deductor tds_deductor_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_deductor
    ADD CONSTRAINT tds_deductor_code_key UNIQUE (code);


--
-- Name: tds_deductor tds_deductor_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_deductor
    ADD CONSTRAINT tds_deductor_pkey PRIMARY KEY (id);


--
-- Name: tds_payment_nature tds_payment_nature_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_payment_nature
    ADD CONSTRAINT tds_payment_nature_code_key UNIQUE (code);


--
-- Name: tds_payment_nature tds_payment_nature_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_payment_nature
    ADD CONSTRAINT tds_payment_nature_pkey PRIMARY KEY (id);


--
-- Name: tds_return_filing_invoice tds_return_filing_invoice_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_return_filing_invoice
    ADD CONSTRAINT tds_return_filing_invoice_pkey PRIMARY KEY (id);


--
-- Name: tds_return_filing tds_return_filing_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_return_filing
    ADD CONSTRAINT tds_return_filing_pkey PRIMARY KEY (filing_id);


--
-- Name: ums_role_cache ums_role_cache_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.ums_role_cache
    ADD CONSTRAINT ums_role_cache_pkey PRIMARY KEY (role_id);


--
-- Name: ums_user_cache ums_user_cache_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.ums_user_cache
    ADD CONSTRAINT ums_user_cache_pkey PRIMARY KEY (user_id);


--
-- Name: unit_of_measure unit_of_measure_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.unit_of_measure
    ADD CONSTRAINT unit_of_measure_code_key UNIQUE (code);


--
-- Name: unit_of_measure unit_of_measure_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.unit_of_measure
    ADD CONSTRAINT unit_of_measure_pkey PRIMARY KEY (id);


--
-- Name: gstr2b_import uq_gstr2b_import_id_mode; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_import
    ADD CONSTRAINT uq_gstr2b_import_id_mode UNIQUE (import_id, is_demo);


--
-- Name: vendor_address vendor_address_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_address
    ADD CONSTRAINT vendor_address_pkey PRIMARY KEY (vendor_address_id);


--
-- Name: vendor_agreement_document vendor_agreement_document_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_agreement_document
    ADD CONSTRAINT vendor_agreement_document_pkey PRIMARY KEY (document_id);


--
-- Name: vendor_agreement vendor_agreement_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_agreement
    ADD CONSTRAINT vendor_agreement_pkey PRIMARY KEY (agreement_id);


--
-- Name: vendor_bank vendor_bank_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_bank
    ADD CONSTRAINT vendor_bank_pkey PRIMARY KEY (vendor_bank_id);


--
-- Name: vendor_bank_verification vendor_bank_verification_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_bank_verification
    ADD CONSTRAINT vendor_bank_verification_pkey PRIMARY KEY (vendor_bank_id);


--
-- Name: vendor_category vendor_category_category_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category
    ADD CONSTRAINT vendor_category_category_code_key UNIQUE (category_code);


--
-- Name: vendor_category_mapping_legacy vendor_category_mapping_legacy_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping_legacy
    ADD CONSTRAINT vendor_category_mapping_legacy_pkey PRIMARY KEY (vendor_category_mapping_id);


--
-- Name: vendor_category_mapping_legacy vendor_category_mapping_legacy_unique; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping_legacy
    ADD CONSTRAINT vendor_category_mapping_legacy_unique UNIQUE (vendor_id, vendor_category_id);


--
-- Name: vendor_category_mapping vendor_category_mapping_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping
    ADD CONSTRAINT vendor_category_mapping_pkey PRIMARY KEY (vendor_category_mapping_id);


--
-- Name: vendor_category vendor_category_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category
    ADD CONSTRAINT vendor_category_pkey PRIMARY KEY (vendor_category_id);


--
-- Name: vendor_category_mapping vendor_engagement_unique; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping
    ADD CONSTRAINT vendor_engagement_unique UNIQUE (vendor_id, department_id, purchase_category_id);


--
-- Name: vendor_nda vendor_nda_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_nda
    ADD CONSTRAINT vendor_nda_pkey PRIMARY KEY (nda_id);


--
-- Name: vendor_note vendor_note_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_note
    ADD CONSTRAINT vendor_note_pkey PRIMARY KEY (note_id);


--
-- Name: vendor_onboarding_request vendor_onboarding_request_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_onboarding_request
    ADD CONSTRAINT vendor_onboarding_request_pkey PRIMARY KEY (id);


--
-- Name: vendor vendor_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor
    ADD CONSTRAINT vendor_pkey PRIMARY KEY (vendor_id);


--
-- Name: vendor_screening_rule vendor_screening_rule_name_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_screening_rule
    ADD CONSTRAINT vendor_screening_rule_name_key UNIQUE (name);


--
-- Name: vendor_screening_rule vendor_screening_rule_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_screening_rule
    ADD CONSTRAINT vendor_screening_rule_pkey PRIMARY KEY (id);


--
-- Name: vendor_tax vendor_tax_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_tax
    ADD CONSTRAINT vendor_tax_pkey PRIMARY KEY (vendor_tax_id);


--
-- Name: vendor_tax vendor_tax_vendor_address_id_registration_type_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_tax
    ADD CONSTRAINT vendor_tax_vendor_address_id_registration_type_key UNIQUE (vendor_address_id, registration_type);


--
-- Name: vendor_tds_profile vendor_tds_profile_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_tds_profile
    ADD CONSTRAINT vendor_tds_profile_pkey PRIMARY KEY (id);


--
-- Name: vendor_tds_profile vendor_tds_profile_vendor_unique; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_tds_profile
    ADD CONSTRAINT vendor_tds_profile_vendor_unique UNIQUE (vendor_id);


--
-- Name: vendor vendor_vendor_code_key; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor
    ADD CONSTRAINT vendor_vendor_code_key UNIQUE (vendor_code);


--
-- Name: work_assignment_rule work_assignment_rule_pkey; Type: CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.work_assignment_rule
    ADD CONSTRAINT work_assignment_rule_pkey PRIMARY KEY (rule_id);


--
-- Name: idx_accounting_export_item_export; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_accounting_export_item_export ON ap.accounting_export_item USING btree (export_id);


--
-- Name: idx_accounting_export_item_source; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_accounting_export_item_source ON ap.accounting_export_item USING btree (source_type, source_id);


--
-- Name: idx_approval_policy_category; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_approval_policy_category ON ap.approval_policy USING btree (purchase_category_id);


--
-- Name: idx_approval_policy_department; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_approval_policy_department ON ap.approval_policy USING btree (department_id);


--
-- Name: idx_audit_log_changed_at; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_audit_log_changed_at ON ap.audit_log USING btree (changed_at);


--
-- Name: idx_audit_new_values; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_audit_new_values ON ap.audit_log USING gin (new_values);


--
-- Name: idx_audit_table_record; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_audit_table_record ON ap.audit_log USING btree (table_name, record_id);


--
-- Name: idx_bulk_import_job_created; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_bulk_import_job_created ON ap.bulk_import_job USING btree (created_at);


--
-- Name: idx_bulk_import_row_job; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_bulk_import_row_job ON ap.bulk_import_row USING btree (job_id);


--
-- Name: idx_grn_line_grn; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_grn_line_grn ON ap.goods_receipt_line USING btree (grn_id);


--
-- Name: idx_grn_line_po_line; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_grn_line_po_line ON ap.goods_receipt_line USING btree (po_line_id);


--
-- Name: idx_grn_po; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_grn_po ON ap.goods_receipt USING btree (po_id);


--
-- Name: idx_grn_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_grn_vendor ON ap.goods_receipt USING btree (vendor_id);


--
-- Name: idx_gstr2b_entry_import; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_gstr2b_entry_import ON ap.gstr2b_entry USING btree (import_id);


--
-- Name: idx_gstr2b_entry_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_gstr2b_entry_invoice ON ap.gstr2b_entry USING btree (matched_invoice_id);


--
-- Name: idx_gstr2b_entry_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_gstr2b_entry_status ON ap.gstr2b_entry USING btree (import_id, match_status);


--
-- Name: idx_gstr2b_entry_supplier; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_gstr2b_entry_supplier ON ap.gstr2b_entry USING btree (supplier_gstin, doc_key);


--
-- Name: idx_gstr2b_import_file; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_gstr2b_import_file ON ap.gstr2b_import USING btree (return_period, file_sha256);


--
-- Name: idx_gstr2b_import_fy; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_gstr2b_import_fy ON ap.gstr2b_import USING btree (financial_year);


--
-- Name: idx_gstr2b_import_period; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_gstr2b_import_period ON ap.gstr2b_import USING btree (return_period);


--
-- Name: idx_gstr2b_review_entry; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_gstr2b_review_entry ON ap.gstr2b_review USING btree (entry_id);


--
-- Name: idx_gstr3b_filing_fy; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_gstr3b_filing_fy ON ap.gstr3b_filing USING btree (financial_year);


--
-- Name: idx_inbound_document_message_id; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_inbound_document_message_id ON ap.inbound_document USING btree (email_message_id);


--
-- Name: idx_inbound_document_raw_data; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_inbound_document_raw_data ON ap.inbound_document USING gin (raw_extracted_data);


--
-- Name: idx_inbound_document_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_inbound_document_status ON ap.inbound_document USING btree (extraction_status);


--
-- Name: idx_invoice_approval_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_approval_invoice ON ap.invoice_approval USING btree (invoice_id);


--
-- Name: idx_invoice_approval_legacy_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_approval_legacy_invoice ON ap.invoice_approval_legacy USING btree (invoice_id);


--
-- Name: idx_invoice_assignment_assignee; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_assignment_assignee ON ap.invoice_assignment USING btree (assignee_user_id);


--
-- Name: idx_invoice_due_date; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_due_date ON ap.invoice USING btree (due_date);


--
-- Name: idx_invoice_gst_approval; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_gst_approval ON ap.invoice_gst USING btree (approval_status, approval_period);


--
-- Name: idx_invoice_gst_claim_period; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_gst_claim_period ON ap.invoice_gst USING btree (claim_period);


--
-- Name: idx_invoice_gst_supplier; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_gst_supplier ON ap.invoice_gst USING btree (supplier_gstin);


--
-- Name: idx_invoice_issue_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_issue_invoice ON ap.invoice_issue USING btree (invoice_id);


--
-- Name: idx_invoice_issue_severity; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_issue_severity ON ap.invoice_issue USING btree (severity);


--
-- Name: idx_invoice_line_po_line; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_line_po_line ON ap.invoice_line USING btree (po_line_id);


--
-- Name: idx_invoice_payment_term_effective_due; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_payment_term_effective_due ON ap.invoice_payment_term USING btree (effective_due_date);


--
-- Name: idx_invoice_payment_term_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_payment_term_status ON ap.invoice_payment_term USING btree (validation_status);


--
-- Name: idx_invoice_po; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_po ON ap.invoice USING btree (po_id);


--
-- Name: idx_invoice_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_status ON ap.invoice USING btree (status_id);


--
-- Name: idx_invoice_tds_applicable; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_tds_applicable ON ap.invoice_tds USING btree (tds_applicable);


--
-- Name: idx_invoice_tds_document_tracking; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_tds_document_tracking ON ap.invoice_tds_document USING btree (invoice_tds_tracking_id);


--
-- Name: idx_invoice_tds_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_tds_invoice ON ap.invoice_tds USING btree (invoice_id);


--
-- Name: idx_invoice_tds_payment_nature; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_tds_payment_nature ON ap.invoice_tds USING btree (payment_nature_id);


--
-- Name: idx_invoice_tds_rate_rule; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_tds_rate_rule ON ap.invoice_tds USING btree (tds_rate_rule_id);


--
-- Name: idx_invoice_tds_rule; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_tds_rule ON ap.invoice_tds USING btree (tds_rule_id);


--
-- Name: idx_invoice_tds_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_tds_status ON ap.invoice_tds USING btree (determination_status);


--
-- Name: idx_invoice_tds_tracking_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_tds_tracking_status ON ap.invoice_tds_tracking USING btree (tracking_status);


--
-- Name: idx_invoice_upload_batch_created; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_upload_batch_created ON ap.invoice_upload_batch USING btree (created_at);


--
-- Name: idx_invoice_upload_batch_item_batch; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_upload_batch_item_batch ON ap.invoice_upload_batch_item USING btree (batch_id);


--
-- Name: idx_invoice_upload_batch_item_path; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_upload_batch_item_path ON ap.invoice_upload_batch_item USING btree (file_path);


--
-- Name: idx_invoice_upload_batch_item_sha; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_upload_batch_item_sha ON ap.invoice_upload_batch_item USING btree (file_sha256);


--
-- Name: idx_invoice_upload_batch_item_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_upload_batch_item_status ON ap.invoice_upload_batch_item USING btree (status);


--
-- Name: idx_invoice_upload_batch_uploaded_by; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_upload_batch_uploaded_by ON ap.invoice_upload_batch USING btree (uploaded_by);


--
-- Name: idx_invoice_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_invoice_vendor ON ap.invoice USING btree (vendor_id);


--
-- Name: idx_itc_allocation_filing; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_itc_allocation_filing ON ap.itc_claim_allocation USING btree (filing_id);


--
-- Name: idx_itc_allocation_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_itc_allocation_invoice ON ap.itc_claim_allocation USING btree (invoice_id);


--
-- Name: idx_notification_created_at; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_notification_created_at ON ap.notification USING btree (created_at);


--
-- Name: idx_notification_entity; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_notification_entity ON ap.notification USING btree (entity_type, entity_id);


--
-- Name: idx_notification_recipient; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_notification_recipient ON ap.notification USING btree (recipient_user_uuid);


--
-- Name: idx_notification_recipient_unread; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_notification_recipient_unread ON ap.notification USING btree (recipient_user_uuid, is_read);


--
-- Name: idx_payment_document_payment; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_payment_document_payment ON ap.payment_document USING btree (payment_id);


--
-- Name: idx_payment_invoice_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_payment_invoice_invoice ON ap.payment_invoice USING btree (invoice_id);


--
-- Name: idx_payment_invoice_invoice_payment; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_payment_invoice_invoice_payment ON ap.payment_invoice USING btree (invoice_id, payment_id);


--
-- Name: idx_payment_invoice_payment; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_payment_invoice_payment ON ap.payment_invoice USING btree (payment_id);


--
-- Name: idx_payment_run_item_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_payment_run_item_invoice ON ap.payment_run_item USING btree (invoice_id);


--
-- Name: idx_payment_run_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_payment_run_status ON ap.payment_run USING btree (status);


--
-- Name: idx_payment_scheduled_date; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_payment_scheduled_date ON ap.payment USING btree (scheduled_date);


--
-- Name: idx_payment_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_payment_vendor ON ap.payment USING btree (vendor_id);


--
-- Name: idx_po_line_po; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_po_line_po ON ap.purchase_order_line USING btree (po_id);


--
-- Name: idx_po_line_pr_line; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_po_line_pr_line ON ap.purchase_order_line USING btree (pr_line_id);


--
-- Name: idx_po_pr; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_po_pr ON ap.purchase_order USING btree (pr_id);


--
-- Name: idx_po_quotation; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_po_quotation ON ap.purchase_order USING btree (quotation_id);


--
-- Name: idx_po_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_po_status ON ap.purchase_order USING btree (status_id);


--
-- Name: idx_po_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_po_vendor ON ap.purchase_order USING btree (vendor_id);


--
-- Name: idx_pr_category; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_pr_category ON ap.purchase_requisition USING btree (purchase_category_id);


--
-- Name: idx_pr_created_by; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_pr_created_by ON ap.purchase_requisition USING btree (created_by);


--
-- Name: idx_pr_department; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_pr_department ON ap.purchase_requisition USING btree (department_id);


--
-- Name: idx_pr_line_pr; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_pr_line_pr ON ap.purchase_requisition_line USING btree (pr_id);


--
-- Name: idx_pr_selected_quotation; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_pr_selected_quotation ON ap.purchase_requisition USING btree (selected_quotation_id);


--
-- Name: idx_pr_selected_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_pr_selected_vendor ON ap.purchase_requisition USING btree (selected_vendor_id);


--
-- Name: idx_pr_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_pr_status ON ap.purchase_requisition USING btree (status_id);


--
-- Name: idx_purchase_category_department; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_purchase_category_department ON ap.purchase_category USING btree (department_id);


--
-- Name: idx_purchase_category_tds_mapping_category; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_purchase_category_tds_mapping_category ON ap.purchase_category_tds_mapping USING btree (purchase_category_id);


--
-- Name: idx_purchase_category_tds_mapping_nature; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_purchase_category_tds_mapping_nature ON ap.purchase_category_tds_mapping USING btree (tds_payment_nature_id);


--
-- Name: idx_quotation_pr; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_quotation_pr ON ap.quotation USING btree (pr_id);


--
-- Name: idx_quotation_rfq; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_quotation_rfq ON ap.quotation USING btree (rfq_id);


--
-- Name: idx_quotation_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_quotation_status ON ap.quotation USING btree (status_id);


--
-- Name: idx_quotation_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_quotation_vendor ON ap.quotation USING btree (vendor_id);


--
-- Name: idx_recurring_schedule_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_recurring_schedule_vendor ON ap.recurring_schedule USING btree (vendor_id);


--
-- Name: idx_rfq_pr; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_rfq_pr ON ap.rfq USING btree (pr_id);


--
-- Name: idx_rfq_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_rfq_status ON ap.rfq USING btree (status_id);


--
-- Name: idx_rfq_vendor_rfq; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_rfq_vendor_rfq ON ap.rfq_vendor USING btree (rfq_id);


--
-- Name: idx_rfq_vendor_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_rfq_vendor_vendor ON ap.rfq_vendor USING btree (vendor_id);


--
-- Name: idx_tax_rate_rule_rule; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tax_rate_rule_rule ON ap.tax_rate_rule USING btree (tax_rule_id);


--
-- Name: idx_tax_rule_category_active; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tax_rule_category_active ON ap.tax_rule USING btree (rule_category, is_active);


--
-- Name: idx_tax_rule_condition_rule; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tax_rule_condition_rule ON ap.tax_rule_condition USING btree (tax_rule_id);


--
-- Name: idx_tax_rule_condition_type_value; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tax_rule_condition_type_value ON ap.tax_rule_condition USING btree (condition_type, condition_value);


--
-- Name: idx_tax_rule_old_section; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tax_rule_old_section ON ap.tax_rule USING btree (old_section);


--
-- Name: idx_tax_rule_tds_deductor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tax_rule_tds_deductor ON ap.tax_rule USING btree (tds_deductor_id);


--
-- Name: idx_tds_challan_allocation_challan; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tds_challan_allocation_challan ON ap.tds_challan_allocation USING btree (challan_id);


--
-- Name: idx_tds_challan_deposit_date; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tds_challan_deposit_date ON ap.tds_challan USING btree (deposit_date);


--
-- Name: idx_tds_deductor_active; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tds_deductor_active ON ap.tds_deductor USING btree (is_active);


--
-- Name: idx_tds_payment_nature_active; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tds_payment_nature_active ON ap.tds_payment_nature USING btree (is_active);


--
-- Name: idx_tds_return_filing_invoice_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tds_return_filing_invoice_invoice ON ap.tds_return_filing_invoice USING btree (invoice_id);


--
-- Name: idx_tds_return_filing_period; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_tds_return_filing_period ON ap.tds_return_filing USING btree (financial_year, quarter);


--
-- Name: idx_vendor_address_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_address_vendor ON ap.vendor_address USING btree (vendor_id);


--
-- Name: idx_vendor_agreement_document_agreement; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_agreement_document_agreement ON ap.vendor_agreement_document USING btree (agreement_id);


--
-- Name: idx_vendor_agreement_vendor_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_agreement_vendor_status ON ap.vendor_agreement USING btree (vendor_id, status);


--
-- Name: idx_vendor_bank_active; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_bank_active ON ap.vendor_bank USING btree (vendor_id, effective_to);


--
-- Name: idx_vendor_bank_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_bank_vendor ON ap.vendor_bank USING btree (vendor_id);


--
-- Name: idx_vendor_country; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_country ON ap.vendor USING btree (country_id);


--
-- Name: idx_vendor_email; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_email ON ap.vendor USING btree (email);


--
-- Name: idx_vendor_engagement_category; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_engagement_category ON ap.vendor_category_mapping USING btree (purchase_category_id);


--
-- Name: idx_vendor_engagement_department; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_engagement_department ON ap.vendor_category_mapping USING btree (department_id);


--
-- Name: idx_vendor_nda_pr; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_nda_pr ON ap.vendor_nda USING btree (pr_id);


--
-- Name: idx_vendor_nda_scope; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_nda_scope ON ap.vendor_nda USING btree (vendor_id, department_id, purchase_category_id);


--
-- Name: idx_vendor_nda_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_nda_status ON ap.vendor_nda USING btree (nda_status_id);


--
-- Name: idx_vendor_nda_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_nda_vendor ON ap.vendor_nda USING btree (vendor_id);


--
-- Name: idx_vendor_note_applied; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_note_applied ON ap.vendor_note USING btree (applied_invoice_id);


--
-- Name: idx_vendor_screening_rule_category; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_screening_rule_category ON ap.vendor_screening_rule USING btree (purchase_category_id);


--
-- Name: idx_vendor_screening_rule_department; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_screening_rule_department ON ap.vendor_screening_rule USING btree (department_id);


--
-- Name: idx_vendor_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_status ON ap.vendor USING btree (status_id);


--
-- Name: idx_vendor_tds_profile_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vendor_tds_profile_vendor ON ap.vendor_tds_profile USING btree (vendor_id);


--
-- Name: idx_vor_assigned_to; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vor_assigned_to ON ap.vendor_onboarding_request USING btree (assigned_to);


--
-- Name: idx_vor_pr; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vor_pr ON ap.vendor_onboarding_request USING btree (pr_id);


--
-- Name: idx_vor_status; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vor_status ON ap.vendor_onboarding_request USING btree (status_id);


--
-- Name: idx_vor_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE INDEX idx_vor_vendor ON ap.vendor_onboarding_request USING btree (vendor_id);


--
-- Name: uq_bulk_import_job_source_ref; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_bulk_import_job_source_ref ON ap.bulk_import_job USING btree (source, source_reference) WHERE (source_reference IS NOT NULL);


--
-- Name: uq_gstr2b_entry_doc; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_gstr2b_entry_doc ON ap.gstr2b_entry USING btree (import_id, supplier_gstin, doc_type, doc_key, is_amendment);


--
-- Name: uq_gstr2b_import_current_period; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_gstr2b_import_current_period ON ap.gstr2b_import USING btree (return_period, is_demo) WHERE is_current;


--
-- Name: uq_gstr3b_filing_arn; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_gstr3b_filing_arn ON ap.gstr3b_filing USING btree (arn);


--
-- Name: uq_gstr3b_filing_period; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_gstr3b_filing_period ON ap.gstr3b_filing USING btree (return_period);


--
-- Name: uq_invoice_upload_batch_source_ref; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_invoice_upload_batch_source_ref ON ap.invoice_upload_batch USING btree (source_type, source_reference) WHERE (source_reference IS NOT NULL);


--
-- Name: uq_itc_allocation_once_per_return; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_itc_allocation_once_per_return ON ap.itc_claim_allocation USING btree (invoice_id, return_period, entry_type);


--
-- Name: uq_payment_run_item_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_payment_run_item_invoice ON ap.payment_run_item USING btree (run_id, invoice_id);


--
-- Name: uq_recurring_occurrence_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_recurring_occurrence_invoice ON ap.recurring_occurrence USING btree (invoice_id) WHERE (invoice_id IS NOT NULL);


--
-- Name: uq_recurring_occurrence_period; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_recurring_occurrence_period ON ap.recurring_occurrence USING btree (schedule_id, period_start);


--
-- Name: uq_tds_challan_allocation_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_tds_challan_allocation_invoice ON ap.tds_challan_allocation USING btree (invoice_id) WHERE is_active;


--
-- Name: uq_tds_challan_identity; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_tds_challan_identity ON ap.tds_challan USING btree (bsr_code, deposit_date, challan_serial_no);


--
-- Name: uq_tds_return_filing_ack; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_tds_return_filing_ack ON ap.tds_return_filing USING btree (acknowledgement_no);


--
-- Name: uq_tds_return_filing_invoice; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_tds_return_filing_invoice ON ap.tds_return_filing_invoice USING btree (filing_id, invoice_id);


--
-- Name: uq_vendor_note_number; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_vendor_note_number ON ap.vendor_note USING btree (vendor_id, note_type, note_number);


--
-- Name: uq_work_assignment_rule_department; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_work_assignment_rule_department ON ap.work_assignment_rule USING btree (department_id) WHERE (is_active AND ((scope)::text = 'DEPARTMENT'::text));


--
-- Name: uq_work_assignment_rule_vendor; Type: INDEX; Schema: ap; Owner: -
--

CREATE UNIQUE INDEX uq_work_assignment_rule_vendor ON ap.work_assignment_rule USING btree (vendor_id) WHERE (is_active AND ((scope)::text = 'VENDOR'::text));


--
-- Name: approver_directory update_approver_directory_modtime; Type: TRIGGER; Schema: ap; Owner: -
--

CREATE TRIGGER update_approver_directory_modtime BEFORE UPDATE ON ap.approver_directory FOR EACH ROW EXECUTE FUNCTION ap.update_modified_column();


--
-- Name: accounting_export_item accounting_export_item_export_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.accounting_export_item
    ADD CONSTRAINT accounting_export_item_export_fk FOREIGN KEY (export_id) REFERENCES ap.accounting_export(export_id) ON DELETE CASCADE;


--
-- Name: bulk_import_row bulk_import_row_job_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.bulk_import_row
    ADD CONSTRAINT bulk_import_row_job_fk FOREIGN KEY (job_id) REFERENCES ap.bulk_import_job(job_id);


--
-- Name: approval_policy fk_approval_policy_department; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approval_policy
    ADD CONSTRAINT fk_approval_policy_department FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: approval_policy_level fk_approval_policy_level_policy; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approval_policy_level
    ADD CONSTRAINT fk_approval_policy_level_policy FOREIGN KEY (approval_policy_id) REFERENCES ap.approval_policy(id) ON DELETE CASCADE;


--
-- Name: approval_policy fk_approval_policy_purchase_category; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.approval_policy
    ADD CONSTRAINT fk_approval_policy_purchase_category FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id);


--
-- Name: department_approver fk_department_approver_department; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department_approver
    ADD CONSTRAINT fk_department_approver_department FOREIGN KEY (department_id) REFERENCES ap.department(id) ON DELETE CASCADE;


--
-- Name: department_purchase_category fk_dpc_department; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department_purchase_category
    ADD CONSTRAINT fk_dpc_department FOREIGN KEY (department_id) REFERENCES ap.department(id) ON DELETE CASCADE;


--
-- Name: department_purchase_category fk_dpc_purchase_category; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.department_purchase_category
    ADD CONSTRAINT fk_dpc_purchase_category FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id) ON DELETE CASCADE;


--
-- Name: goods_receipt fk_goods_receipt_po; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.goods_receipt
    ADD CONSTRAINT fk_goods_receipt_po FOREIGN KEY (po_id) REFERENCES ap.purchase_order(id);


--
-- Name: inbound_document fk_inbound_document_invoice; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.inbound_document
    ADD CONSTRAINT fk_inbound_document_invoice FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: invoice_approval fk_invoice_approval_policy; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval
    ADD CONSTRAINT fk_invoice_approval_policy FOREIGN KEY (approval_policy_id) REFERENCES ap.approval_policy(id);


--
-- Name: invoice_approval_step fk_invoice_approval_step_approval; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_step
    ADD CONSTRAINT fk_invoice_approval_step_approval FOREIGN KEY (invoice_approval_id) REFERENCES ap.invoice_approval(invoice_approval_id) ON DELETE CASCADE;


--
-- Name: invoice_approval_step_approver fk_invoice_approval_step_approver_step; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_step_approver
    ADD CONSTRAINT fk_invoice_approval_step_approver_step FOREIGN KEY (approval_step_id) REFERENCES ap.invoice_approval_step(id) ON DELETE CASCADE;


--
-- Name: invoice_approval_step fk_invoice_approval_step_department; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_step
    ADD CONSTRAINT fk_invoice_approval_step_department FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: purchase_order_line fk_po_line_po; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order_line
    ADD CONSTRAINT fk_po_line_po FOREIGN KEY (po_id) REFERENCES ap.purchase_order(id) ON DELETE CASCADE;


--
-- Name: purchase_order_line fk_po_line_pr_line; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order_line
    ADD CONSTRAINT fk_po_line_pr_line FOREIGN KEY (pr_line_id) REFERENCES ap.purchase_requisition_line(id);


--
-- Name: purchase_order fk_po_payment_term; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order
    ADD CONSTRAINT fk_po_payment_term FOREIGN KEY (payment_term_id) REFERENCES ap.payment_term(payment_term_id);


--
-- Name: purchase_order fk_po_pr; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order
    ADD CONSTRAINT fk_po_pr FOREIGN KEY (pr_id) REFERENCES ap.purchase_requisition(id);


--
-- Name: purchase_order fk_po_quotation; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order
    ADD CONSTRAINT fk_po_quotation FOREIGN KEY (quotation_id) REFERENCES ap.quotation(id);


--
-- Name: purchase_order fk_po_status; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order
    ADD CONSTRAINT fk_po_status FOREIGN KEY (status_id) REFERENCES ap.status_master(status_id);


--
-- Name: purchase_order fk_po_vendor; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_order
    ADD CONSTRAINT fk_po_vendor FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: purchase_requisition fk_pr_department; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition
    ADD CONSTRAINT fk_pr_department FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: purchase_requisition_line fk_pr_line_pr; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition_line
    ADD CONSTRAINT fk_pr_line_pr FOREIGN KEY (pr_id) REFERENCES ap.purchase_requisition(id) ON DELETE CASCADE;


--
-- Name: purchase_requisition fk_pr_purchase_category; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition
    ADD CONSTRAINT fk_pr_purchase_category FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id);


--
-- Name: purchase_requisition fk_pr_selected_quotation; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition
    ADD CONSTRAINT fk_pr_selected_quotation FOREIGN KEY (selected_quotation_id) REFERENCES ap.quotation(id);


--
-- Name: purchase_requisition fk_pr_status; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition
    ADD CONSTRAINT fk_pr_status FOREIGN KEY (status_id) REFERENCES ap.status_master(status_id);


--
-- Name: purchase_requisition fk_pr_vendor; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_requisition
    ADD CONSTRAINT fk_pr_vendor FOREIGN KEY (selected_vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: purchase_category fk_purchase_category_department; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_category
    ADD CONSTRAINT fk_purchase_category_department FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: quotation fk_quotation_pr; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.quotation
    ADD CONSTRAINT fk_quotation_pr FOREIGN KEY (pr_id) REFERENCES ap.purchase_requisition(id) ON DELETE CASCADE;


--
-- Name: quotation fk_quotation_rfq; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.quotation
    ADD CONSTRAINT fk_quotation_rfq FOREIGN KEY (rfq_id) REFERENCES ap.rfq(id) ON DELETE SET NULL;


--
-- Name: quotation fk_quotation_status; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.quotation
    ADD CONSTRAINT fk_quotation_status FOREIGN KEY (status_id) REFERENCES ap.status_master(status_id);


--
-- Name: quotation fk_quotation_vendor; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.quotation
    ADD CONSTRAINT fk_quotation_vendor FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: rfq fk_rfq_pr; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq
    ADD CONSTRAINT fk_rfq_pr FOREIGN KEY (pr_id) REFERENCES ap.purchase_requisition(id) ON DELETE CASCADE;


--
-- Name: rfq fk_rfq_status; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq
    ADD CONSTRAINT fk_rfq_status FOREIGN KEY (status_id) REFERENCES ap.status_master(status_id);


--
-- Name: rfq_vendor fk_rfq_vendor_rfq; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq_vendor
    ADD CONSTRAINT fk_rfq_vendor_rfq FOREIGN KEY (rfq_id) REFERENCES ap.rfq(id) ON DELETE CASCADE;


--
-- Name: rfq_vendor fk_rfq_vendor_vendor; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.rfq_vendor
    ADD CONSTRAINT fk_rfq_vendor_vendor FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: vendor_nda fk_vendor_nda_category; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_nda
    ADD CONSTRAINT fk_vendor_nda_category FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id);


--
-- Name: vendor_nda fk_vendor_nda_department; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_nda
    ADD CONSTRAINT fk_vendor_nda_department FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: vendor_nda fk_vendor_nda_pr; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_nda
    ADD CONSTRAINT fk_vendor_nda_pr FOREIGN KEY (pr_id) REFERENCES ap.purchase_requisition(id);


--
-- Name: vendor_nda fk_vendor_nda_status; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_nda
    ADD CONSTRAINT fk_vendor_nda_status FOREIGN KEY (nda_status_id) REFERENCES ap.status_master(status_id);


--
-- Name: vendor_nda fk_vendor_nda_template; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_nda
    ADD CONSTRAINT fk_vendor_nda_template FOREIGN KEY (template_id) REFERENCES ap.nda_template(id);


--
-- Name: vendor_nda fk_vendor_nda_vendor; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_nda
    ADD CONSTRAINT fk_vendor_nda_vendor FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: vendor_screening_rule fk_vendor_screening_rule_category; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_screening_rule
    ADD CONSTRAINT fk_vendor_screening_rule_category FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id);


--
-- Name: vendor_screening_rule fk_vendor_screening_rule_department; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_screening_rule
    ADD CONSTRAINT fk_vendor_screening_rule_department FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: vendor_onboarding_request fk_vor_department; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_onboarding_request
    ADD CONSTRAINT fk_vor_department FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: vendor_onboarding_request fk_vor_engagement; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_onboarding_request
    ADD CONSTRAINT fk_vor_engagement FOREIGN KEY (engagement_id) REFERENCES ap.vendor_category_mapping(vendor_category_mapping_id);


--
-- Name: vendor_onboarding_request fk_vor_pr; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_onboarding_request
    ADD CONSTRAINT fk_vor_pr FOREIGN KEY (pr_id) REFERENCES ap.purchase_requisition(id);


--
-- Name: vendor_onboarding_request fk_vor_purchase_category; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_onboarding_request
    ADD CONSTRAINT fk_vor_purchase_category FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id);


--
-- Name: vendor_onboarding_request fk_vor_status; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_onboarding_request
    ADD CONSTRAINT fk_vor_status FOREIGN KEY (status_id) REFERENCES ap.status_master(status_id);


--
-- Name: vendor_onboarding_request fk_vor_vendor; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_onboarding_request
    ADD CONSTRAINT fk_vor_vendor FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: goods_receipt_line goods_receipt_line_grn_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.goods_receipt_line
    ADD CONSTRAINT goods_receipt_line_grn_id_fkey FOREIGN KEY (grn_id) REFERENCES ap.goods_receipt(grn_id) ON DELETE CASCADE;


--
-- Name: goods_receipt goods_receipt_vendor_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.goods_receipt
    ADD CONSTRAINT goods_receipt_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: gstr2b_entry gstr2b_entry_import_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_entry
    ADD CONSTRAINT gstr2b_entry_import_fk FOREIGN KEY (import_id) REFERENCES ap.gstr2b_import(import_id) ON DELETE CASCADE;


--
-- Name: gstr2b_entry gstr2b_entry_import_mode_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_entry
    ADD CONSTRAINT gstr2b_entry_import_mode_fk FOREIGN KEY (import_id, is_demo) REFERENCES ap.gstr2b_import(import_id, is_demo) ON DELETE CASCADE;


--
-- Name: gstr2b_entry gstr2b_entry_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_entry
    ADD CONSTRAINT gstr2b_entry_invoice_fk FOREIGN KEY (matched_invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: gstr2b_entry gstr2b_entry_note_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_entry
    ADD CONSTRAINT gstr2b_entry_note_fk FOREIGN KEY (matched_note_id) REFERENCES ap.vendor_note(note_id);


--
-- Name: gstr2b_review gstr2b_review_entry_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.gstr2b_review
    ADD CONSTRAINT gstr2b_review_entry_fk FOREIGN KEY (entry_id) REFERENCES ap.gstr2b_entry(entry_id) ON DELETE CASCADE;


--
-- Name: inbound_document inbound_document_vendor_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.inbound_document
    ADD CONSTRAINT inbound_document_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: invoice_approval invoice_approval_invoice_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval
    ADD CONSTRAINT invoice_approval_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice_approval invoice_approval_invoice_issue_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval
    ADD CONSTRAINT invoice_approval_invoice_issue_id_fkey FOREIGN KEY (invoice_issue_id) REFERENCES ap.invoice_issue(invoice_issue_id);


--
-- Name: invoice_approval_legacy invoice_approval_legacy_invoice_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_legacy
    ADD CONSTRAINT invoice_approval_legacy_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice_approval_legacy invoice_approval_legacy_invoice_issue_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_approval_legacy
    ADD CONSTRAINT invoice_approval_legacy_invoice_issue_id_fkey FOREIGN KEY (invoice_issue_id) REFERENCES ap.invoice_issue(invoice_issue_id);


--
-- Name: invoice_assignment invoice_assignment_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_assignment
    ADD CONSTRAINT invoice_assignment_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice_assignment invoice_assignment_rule_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_assignment
    ADD CONSTRAINT invoice_assignment_rule_fk FOREIGN KEY (rule_id) REFERENCES ap.work_assignment_rule(rule_id);


--
-- Name: invoice_attachment invoice_attachment_invoice_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_attachment
    ADD CONSTRAINT invoice_attachment_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice invoice_currency_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_currency_id_fkey FOREIGN KEY (currency_id) REFERENCES ap.currency(currency_id);


--
-- Name: invoice invoice_department_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_department_id_fkey FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: invoice invoice_grn_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_grn_id_fkey FOREIGN KEY (grn_id) REFERENCES ap.goods_receipt(grn_id);


--
-- Name: invoice_gst invoice_gst_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_gst
    ADD CONSTRAINT invoice_gst_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice invoice_inbound_document_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_inbound_document_id_fkey FOREIGN KEY (inbound_document_id) REFERENCES ap.inbound_document(inbound_document_id);


--
-- Name: invoice_issue invoice_issue_invoice_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_issue
    ADD CONSTRAINT invoice_issue_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice_issue invoice_issue_status_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_issue
    ADD CONSTRAINT invoice_issue_status_id_fkey FOREIGN KEY (status_id) REFERENCES ap.status_master(status_id);


--
-- Name: invoice_line invoice_line_invoice_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_line
    ADD CONSTRAINT invoice_line_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice_line invoice_line_tax_type_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_line
    ADD CONSTRAINT invoice_line_tax_type_id_fkey FOREIGN KEY (tax_type_id) REFERENCES ap.tax_type(tax_type_id);


--
-- Name: invoice_payment_term invoice_payment_term_agreement_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_payment_term
    ADD CONSTRAINT invoice_payment_term_agreement_fk FOREIGN KEY (agreement_id) REFERENCES ap.vendor_agreement(agreement_id);


--
-- Name: invoice invoice_payment_term_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_payment_term_id_fkey FOREIGN KEY (payment_term_id) REFERENCES ap.payment_term(payment_term_id);


--
-- Name: invoice_payment_term invoice_payment_term_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_payment_term
    ADD CONSTRAINT invoice_payment_term_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice_payment_term invoice_payment_term_vendor_term_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_payment_term
    ADD CONSTRAINT invoice_payment_term_vendor_term_fk FOREIGN KEY (vendor_master_term_id) REFERENCES ap.payment_term(payment_term_id);


--
-- Name: invoice invoice_purchase_category_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_purchase_category_id_fkey FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id);


--
-- Name: invoice invoice_status_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_status_id_fkey FOREIGN KEY (status_id) REFERENCES ap.status_master(status_id);


--
-- Name: invoice_tds_document invoice_tds_document_tracking_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds_document
    ADD CONSTRAINT invoice_tds_document_tracking_fk FOREIGN KEY (invoice_tds_tracking_id) REFERENCES ap.invoice_tds_tracking(id) ON DELETE CASCADE;


--
-- Name: invoice_tds invoice_tds_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds
    ADD CONSTRAINT invoice_tds_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice_tds invoice_tds_payment_nature_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds
    ADD CONSTRAINT invoice_tds_payment_nature_fk FOREIGN KEY (payment_nature_id) REFERENCES ap.tds_payment_nature(id) ON DELETE RESTRICT;


--
-- Name: invoice_tds invoice_tds_rate_rule_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds
    ADD CONSTRAINT invoice_tds_rate_rule_fk FOREIGN KEY (tds_rate_rule_id) REFERENCES ap.tax_rate_rule(tax_rate_rule_id) ON DELETE RESTRICT;


--
-- Name: invoice_tds invoice_tds_rule_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds
    ADD CONSTRAINT invoice_tds_rule_fk FOREIGN KEY (tds_rule_id) REFERENCES ap.tax_rule(tax_rule_id) ON DELETE RESTRICT;


--
-- Name: invoice_tds_tracking invoice_tds_tracking_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_tds_tracking
    ADD CONSTRAINT invoice_tds_tracking_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id) ON DELETE CASCADE;


--
-- Name: invoice_upload_batch_item invoice_upload_batch_item_batch_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_upload_batch_item
    ADD CONSTRAINT invoice_upload_batch_item_batch_fk FOREIGN KEY (batch_id) REFERENCES ap.invoice_upload_batch(batch_id);


--
-- Name: invoice_upload_batch_item invoice_upload_batch_item_duplicate_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_upload_batch_item
    ADD CONSTRAINT invoice_upload_batch_item_duplicate_fk FOREIGN KEY (duplicate_of_item_id) REFERENCES ap.invoice_upload_batch_item(item_id);


--
-- Name: invoice_upload_batch_item invoice_upload_batch_item_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice_upload_batch_item
    ADD CONSTRAINT invoice_upload_batch_item_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: invoice invoice_vendor_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.invoice
    ADD CONSTRAINT invoice_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: itc_claim_allocation itc_allocation_filing_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.itc_claim_allocation
    ADD CONSTRAINT itc_allocation_filing_fk FOREIGN KEY (filing_id) REFERENCES ap.gstr3b_filing(filing_id);


--
-- Name: itc_claim_allocation itc_allocation_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.itc_claim_allocation
    ADD CONSTRAINT itc_allocation_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice_gst(invoice_id);


--
-- Name: payment payment_currency_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment
    ADD CONSTRAINT payment_currency_id_fkey FOREIGN KEY (currency_id) REFERENCES ap.currency(currency_id);


--
-- Name: payment_document payment_document_payment_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_document
    ADD CONSTRAINT payment_document_payment_fk FOREIGN KEY (payment_id) REFERENCES ap.payment(payment_id) ON DELETE CASCADE;


--
-- Name: payment_invoice payment_invoice_invoice_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_invoice
    ADD CONSTRAINT payment_invoice_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: payment_invoice payment_invoice_payment_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_invoice
    ADD CONSTRAINT payment_invoice_payment_id_fkey FOREIGN KEY (payment_id) REFERENCES ap.payment(payment_id) ON DELETE CASCADE;


--
-- Name: payment_run_item payment_run_item_bank_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_run_item
    ADD CONSTRAINT payment_run_item_bank_fk FOREIGN KEY (vendor_bank_id) REFERENCES ap.vendor_bank(vendor_bank_id);


--
-- Name: payment_run_item payment_run_item_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_run_item
    ADD CONSTRAINT payment_run_item_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: payment_run_item payment_run_item_payment_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_run_item
    ADD CONSTRAINT payment_run_item_payment_fk FOREIGN KEY (payment_id) REFERENCES ap.payment(payment_id);


--
-- Name: payment_run_item payment_run_item_run_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_run_item
    ADD CONSTRAINT payment_run_item_run_fk FOREIGN KEY (run_id) REFERENCES ap.payment_run(run_id) ON DELETE CASCADE;


--
-- Name: payment_run_item payment_run_item_vendor_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment_run_item
    ADD CONSTRAINT payment_run_item_vendor_fk FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: payment payment_status_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment
    ADD CONSTRAINT payment_status_id_fkey FOREIGN KEY (status_id) REFERENCES ap.status_master(status_id);


--
-- Name: payment payment_vendor_bank_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment
    ADD CONSTRAINT payment_vendor_bank_id_fkey FOREIGN KEY (vendor_bank_id) REFERENCES ap.vendor_bank(vendor_bank_id);


--
-- Name: payment payment_vendor_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.payment
    ADD CONSTRAINT payment_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: purchase_category_tds_mapping purchase_category_tds_mapping_category_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_category_tds_mapping
    ADD CONSTRAINT purchase_category_tds_mapping_category_fk FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id) ON DELETE CASCADE;


--
-- Name: purchase_category_tds_mapping purchase_category_tds_mapping_nature_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.purchase_category_tds_mapping
    ADD CONSTRAINT purchase_category_tds_mapping_nature_fk FOREIGN KEY (tds_payment_nature_id) REFERENCES ap.tds_payment_nature(id) ON DELETE RESTRICT;


--
-- Name: recurring_occurrence recurring_occurrence_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_occurrence
    ADD CONSTRAINT recurring_occurrence_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: recurring_occurrence recurring_occurrence_schedule_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_occurrence
    ADD CONSTRAINT recurring_occurrence_schedule_fk FOREIGN KEY (schedule_id) REFERENCES ap.recurring_schedule(schedule_id);


--
-- Name: recurring_schedule recurring_schedule_agreement_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_schedule
    ADD CONSTRAINT recurring_schedule_agreement_fk FOREIGN KEY (agreement_id) REFERENCES ap.vendor_agreement(agreement_id);


--
-- Name: recurring_schedule recurring_schedule_category_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_schedule
    ADD CONSTRAINT recurring_schedule_category_fk FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id);


--
-- Name: recurring_schedule recurring_schedule_department_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_schedule
    ADD CONSTRAINT recurring_schedule_department_fk FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: recurring_schedule recurring_schedule_vendor_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.recurring_schedule
    ADD CONSTRAINT recurring_schedule_vendor_fk FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: tax_rate_rule tax_rate_rule_tax_rule_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rate_rule
    ADD CONSTRAINT tax_rate_rule_tax_rule_id_fkey FOREIGN KEY (tax_rule_id) REFERENCES ap.tax_rule(tax_rule_id) ON DELETE CASCADE;


--
-- Name: tax_rule_condition tax_rule_condition_tax_rule_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rule_condition
    ADD CONSTRAINT tax_rule_condition_tax_rule_id_fkey FOREIGN KEY (tax_rule_id) REFERENCES ap.tax_rule(tax_rule_id) ON DELETE CASCADE;


--
-- Name: tax_rule tax_rule_tax_type_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rule
    ADD CONSTRAINT tax_rule_tax_type_id_fkey FOREIGN KEY (tax_type_id) REFERENCES ap.tax_type(tax_type_id);


--
-- Name: tax_rule tax_rule_tds_deductor_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_rule
    ADD CONSTRAINT tax_rule_tds_deductor_fk FOREIGN KEY (tds_deductor_id) REFERENCES ap.tds_deductor(id) ON DELETE RESTRICT;


--
-- Name: tax_type tax_type_country_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tax_type
    ADD CONSTRAINT tax_type_country_id_fkey FOREIGN KEY (country_id) REFERENCES ap.country(country_id);


--
-- Name: tds_challan_allocation tds_challan_allocation_challan_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_challan_allocation
    ADD CONSTRAINT tds_challan_allocation_challan_fk FOREIGN KEY (challan_id) REFERENCES ap.tds_challan(challan_id);


--
-- Name: tds_challan_allocation tds_challan_allocation_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_challan_allocation
    ADD CONSTRAINT tds_challan_allocation_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: tds_return_filing_invoice tds_return_filing_invoice_filing_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_return_filing_invoice
    ADD CONSTRAINT tds_return_filing_invoice_filing_fk FOREIGN KEY (filing_id) REFERENCES ap.tds_return_filing(filing_id);


--
-- Name: tds_return_filing_invoice tds_return_filing_invoice_invoice_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.tds_return_filing_invoice
    ADD CONSTRAINT tds_return_filing_invoice_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: vendor_address vendor_address_country_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_address
    ADD CONSTRAINT vendor_address_country_id_fkey FOREIGN KEY (country_id) REFERENCES ap.country(country_id);


--
-- Name: vendor_address vendor_address_vendor_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_address
    ADD CONSTRAINT vendor_address_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id) ON DELETE CASCADE;


--
-- Name: vendor_agreement_document vendor_agreement_document_agreement_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_agreement_document
    ADD CONSTRAINT vendor_agreement_document_agreement_fk FOREIGN KEY (agreement_id) REFERENCES ap.vendor_agreement(agreement_id) ON DELETE CASCADE;


--
-- Name: vendor_agreement vendor_agreement_payment_term_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_agreement
    ADD CONSTRAINT vendor_agreement_payment_term_fk FOREIGN KEY (payment_term_id) REFERENCES ap.payment_term(payment_term_id);


--
-- Name: vendor_agreement vendor_agreement_vendor_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_agreement
    ADD CONSTRAINT vendor_agreement_vendor_fk FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: vendor_bank vendor_bank_vendor_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_bank
    ADD CONSTRAINT vendor_bank_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id) ON DELETE CASCADE;


--
-- Name: vendor_bank_verification vendor_bank_verification_bank_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_bank_verification
    ADD CONSTRAINT vendor_bank_verification_bank_fk FOREIGN KEY (vendor_bank_id) REFERENCES ap.vendor_bank(vendor_bank_id) ON DELETE CASCADE;


--
-- Name: vendor_category_mapping_legacy vendor_category_mapping_legacy_category_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping_legacy
    ADD CONSTRAINT vendor_category_mapping_legacy_category_fk FOREIGN KEY (vendor_category_id) REFERENCES ap.vendor_category(vendor_category_id);


--
-- Name: vendor_category_mapping_legacy vendor_category_mapping_legacy_vendor_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping_legacy
    ADD CONSTRAINT vendor_category_mapping_legacy_vendor_fk FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: vendor_category_mapping vendor_category_mapping_vendor_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping
    ADD CONSTRAINT vendor_category_mapping_vendor_fk FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: vendor_category vendor_category_parent_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category
    ADD CONSTRAINT vendor_category_parent_fk FOREIGN KEY (parent_category_id) REFERENCES ap.vendor_category(vendor_category_id);


--
-- Name: vendor vendor_country_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor
    ADD CONSTRAINT vendor_country_id_fkey FOREIGN KEY (country_id) REFERENCES ap.country(country_id);


--
-- Name: vendor vendor_currency_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor
    ADD CONSTRAINT vendor_currency_id_fkey FOREIGN KEY (currency_id) REFERENCES ap.currency(currency_id);


--
-- Name: vendor_category_mapping vendor_engagement_department_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping
    ADD CONSTRAINT vendor_engagement_department_fk FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: vendor_category_mapping vendor_engagement_purchase_category_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_category_mapping
    ADD CONSTRAINT vendor_engagement_purchase_category_fk FOREIGN KEY (purchase_category_id) REFERENCES ap.purchase_category(id);


--
-- Name: vendor_note vendor_note_applied_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_note
    ADD CONSTRAINT vendor_note_applied_fk FOREIGN KEY (applied_invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: vendor_note vendor_note_reference_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_note
    ADD CONSTRAINT vendor_note_reference_fk FOREIGN KEY (reference_invoice_id) REFERENCES ap.invoice(invoice_id);


--
-- Name: vendor_note vendor_note_vendor_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_note
    ADD CONSTRAINT vendor_note_vendor_fk FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- Name: vendor vendor_payment_term_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor
    ADD CONSTRAINT vendor_payment_term_id_fkey FOREIGN KEY (payment_term_id) REFERENCES ap.payment_term(payment_term_id);


--
-- Name: vendor vendor_status_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor
    ADD CONSTRAINT vendor_status_id_fkey FOREIGN KEY (status_id) REFERENCES ap.status_master(status_id);


--
-- Name: vendor_tax vendor_tax_vendor_address_id_fkey; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_tax
    ADD CONSTRAINT vendor_tax_vendor_address_id_fkey FOREIGN KEY (vendor_address_id) REFERENCES ap.vendor_address(vendor_address_id);


--
-- Name: vendor_tds_profile vendor_tds_profile_vendor_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.vendor_tds_profile
    ADD CONSTRAINT vendor_tds_profile_vendor_fk FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id) ON DELETE CASCADE;


--
-- Name: work_assignment_rule work_assignment_rule_department_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.work_assignment_rule
    ADD CONSTRAINT work_assignment_rule_department_fk FOREIGN KEY (department_id) REFERENCES ap.department(id);


--
-- Name: work_assignment_rule work_assignment_rule_vendor_fk; Type: FK CONSTRAINT; Schema: ap; Owner: -
--

ALTER TABLE ONLY ap.work_assignment_rule
    ADD CONSTRAINT work_assignment_rule_vendor_fk FOREIGN KEY (vendor_id) REFERENCES ap.vendor(vendor_id);


--
-- PostgreSQL database dump complete
--


