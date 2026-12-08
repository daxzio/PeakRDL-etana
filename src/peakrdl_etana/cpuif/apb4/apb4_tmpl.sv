
// Request
logic is_active;
always_ff {{get_always_ff_event(cpuif.reset)}} begin
    if({{get_resetsignal(cpuif.reset)}}) begin
        is_active <= '0;
        cpuif_req <= '0;
        cpuif_req_is_wr <= '0;
        cpuif_addr <= '0;
{%- if ds.needs_decoded_wr_datapath %}
        cpuif_wr_data <= '0;
        cpuif_wr_biten <= '0;
{%- endif %}
    end else begin
        if(~is_active) begin
            if({{cpuif.signal("psel")}}) begin
                is_active <= '1;
                cpuif_req <= '1;
                cpuif_req_is_wr <= {{cpuif.signal("pwrite")}};
                {%- if cpuif.data_width_bytes == 1 %}
                cpuif_addr <= {{cpuif.signal("paddr")}}[{{cpuif.addr_width-1}}:0];
                {%- else %}
                cpuif_addr <= { {{-cpuif.signal("paddr")}}[{{cpuif.addr_width-1}}:{{clog2(cpuif.data_width_bytes)}}], {{clog2(cpuif.data_width_bytes)}}'b0};
                {%- endif %}
{%- if ds.needs_decoded_wr_datapath %}
                cpuif_wr_data <= {{cpuif.signal("pwdata")}};
                for(int i=0; i<{{cpuif.data_width_bytes}}; i++) begin
                    cpuif_wr_biten[i*8 +: 8] <= {8{ {{-cpuif.signal("pstrb")}}[i]}};
                end
{%- endif %}
            end
        end else begin
            cpuif_req <= '0;
            if(cpuif_rd_ack || cpuif_wr_ack) begin
                is_active <= '0;
            end
        end
    end
end

// Response
assign {{cpuif.signal("pready")}} = cpuif_rd_ack | cpuif_wr_ack;
assign {{cpuif.signal("prdata")}} = cpuif_rd_data;
assign {{cpuif.signal("pslverr")}} = cpuif_rd_err | cpuif_wr_err;

// Unused APB4 inputs (kept for spec compliance): this flattened handshake
// triggers on psel alone; pprot and the byte-lane address bits are not read.
{%- if cpuif.data_width_bytes > 1 %}
wire unused_apb4_pins = &{1'b0, {{cpuif.signal("penable")}}, {{cpuif.signal("pprot")}}, {{cpuif.signal("paddr")}}[{{clog2(cpuif.data_width_bytes)-1}}:0]{%- if not ds.needs_decoded_wr_datapath %}, {{cpuif.signal("pwdata")}}, {{cpuif.signal("pstrb")}}{%- endif %}};
{%- else %}
wire unused_apb4_pins = &{1'b0, {{cpuif.signal("penable")}}, {{cpuif.signal("pprot")}}{%- if not ds.needs_decoded_wr_datapath %}, {{cpuif.signal("pwdata")}}{%- endif %}};
{%- endif %}
{%- if not ds.needs_decoded_wr_datapath %}
assign cpuif_wr_data = '0;
assign cpuif_wr_biten = '0;
{%- endif %}
