// AHB Transfer Types
//localparam logic [1:0] HTRANS_IDLE   = 2'b00;
//localparam logic [1:0] HTRANS_BUSY   = 2'b01;
localparam logic [1:0] HTRANS_NONSEQ = 2'b10;
localparam logic [1:0] HTRANS_SEQ    = 2'b11;

// AHB Response Types
localparam logic HRESP_OKAY  = 1'b0;
localparam logic HRESP_ERROR = 1'b1;

// Request
logic is_active;
logic [{{cpuif.addr_width-1}}:0] addr_captured;
{%- if cpuif.data_width_bytes > 1 %}
logic [{{clog2(cpuif.data_width_bytes)-1}}:0] addr_offset_captured;
{%- endif %}
logic write_captured;
logic [2:0] size_captured;

// An address phase may only be accepted while the bus is ready. During a data
// phase the master already drives the *next* transfer's address, but it is only
// handed over on the edge that acks the current one, so bus_ready gates it.
// The bus HREADY input gates it too: with other slaves on the bus, HREADY low
// means another slave's data phase is stalled and the address phase is held.
// An ERROR completion takes two cycles (HREADY low, then high), and no address
// phase is accepted in the first.
logic bus_ready;
logic accept_addr;
logic req_sent;
logic req_stalled;
logic err_first;
logic err_second;
assign err_first   = is_active & (cpuif_rd_ack | cpuif_wr_ack) & (cpuif_rd_err | cpuif_wr_err);
assign bus_ready   = (~is_active) | ((cpuif_rd_ack | cpuif_wr_ack) & ~err_first);
assign req_stalled = cpuif_req_is_wr ? cpuif_req_stall_wr : cpuif_req_stall_rd;
assign accept_addr = bus_ready
                  && {{cpuif.signal("hready_in")}}
                  && {{cpuif.signal("hsel")}}
                  && ({{cpuif.signal("htrans")}} == HTRANS_NONSEQ || {{cpuif.signal("htrans")}} == HTRANS_SEQ);

always {{get_always_ff_event(cpuif.reset)}} begin
    if({{get_resetsignal(cpuif.reset)}}) begin
        addr_captured <= '0;
        {%- if cpuif.data_width_bytes > 1 %}
        addr_offset_captured <= '0;
        {%- endif %}
        write_captured <= '0;
        size_captured <= '0;
    end else if(accept_addr) begin
        // Capture word-aligned address for register selection
        {%- if cpuif.data_width_bytes == 1 %}
        addr_captured <= {{cpuif.signal("haddr")}}[{{cpuif.addr_width-1}}:0];
        {%- else %}
        addr_captured <= { {{-cpuif.signal("haddr")}}[{{cpuif.addr_width-1}}:{{clog2(cpuif.data_width_bytes)}}], {{clog2(cpuif.data_width_bytes)}}'b0};
        // Capture original address offset for byte enable calculation
        addr_offset_captured <= {{cpuif.signal("haddr")}}[0+:{{clog2(cpuif.data_width_bytes)}}];
        {%- endif %}
        write_captured <= {{cpuif.signal("hwrite")}};
        size_captured <= {{cpuif.signal("hsize")}};
    end
end

always {{get_always_ff_event(cpuif.reset)}} begin
    if({{get_resetsignal(cpuif.reset)}}) begin
        is_active <= '0;
        req_sent <= '0;
        err_second <= '0;
        cpuif_req <= '0;
        cpuif_req_is_wr <= '0;
        cpuif_addr <= '0;
        cpuif_wr_data <= '0;
        cpuif_wr_biten <= '0;
    end else begin
        err_second <= err_first;
        if(~is_active) begin
            // Address Phase: wait for a transfer to start
            cpuif_req <= '0;
            if(accept_addr) begin
                is_active <= '1;
            end
        end else begin
            // Data phase, first cycle: one request per transfer, with the
            // write data the master drives in this cycle.
            if(~req_sent) begin
                req_sent <= '1;
                cpuif_req <= '1;
                cpuif_req_is_wr <= write_captured;
                cpuif_addr <= addr_captured;

                // AMBA places write data on the active byte lane(s) of HWDATA.
                // Capture the full bus; HSIZE + HADDR select which lanes via wr_biten.
                cpuif_wr_data <= {{cpuif.signal("hwdata")}};

                // Generate byte enable based on captured HSIZE and original address offset
                cpuif_wr_biten <= '0;
                case(size_captured)
                    3'b000: begin // Byte access
                        {%- if cpuif.data_width_bytes == 1 %}
                        cpuif_wr_biten <= '1;
                        {%- else %}
                        cpuif_wr_biten[addr_offset_captured*8 +: 8] <= '1;
                        {%- endif %}
                    end
                    {%- if cpuif.data_width_bytes >= 2 %}
                    3'b001: begin // Halfword access
                        {%- if cpuif.data_width_bytes == 2 %}
                        cpuif_wr_biten <= '1;
                        {%- else %}
                        cpuif_wr_biten[addr_offset_captured[{{clog2(cpuif.data_width_bytes)-1}}:1]*16 +: 16] <= '1;
                        {%- endif %}
                    end
                    {%- endif %}
                    {%- if cpuif.data_width_bytes >= 4 %}
                    3'b010: begin // Word access
                        {%- if cpuif.data_width_bytes == 4 %}
                        cpuif_wr_biten <= '1;
                        {%- else %}
                        cpuif_wr_biten[addr_offset_captured[{{clog2(cpuif.data_width_bytes)-1}}:2]*32 +: 32] <= '1;
                        {%- endif %}
                    end
                    {%- endif %}
                    {%- if cpuif.data_width_bytes >= 8 %}
                    3'b011: begin // Doubleword access
                        {%- if cpuif.data_width_bytes == 8 %}
                        cpuif_wr_biten <= '1;
                        {%- else %}
                        cpuif_wr_biten[addr_offset_captured[{{clog2(cpuif.data_width_bytes)-1}}:3]*64 +: 64] <= '1;
                        {%- endif %}
                    end
                    {%- endif %}
                    {%- if cpuif.data_width_bytes >= 16 %}
                    3'b100: begin // 128-bit access
                        {%- if cpuif.data_width_bytes == 16 %}
                        cpuif_wr_biten <= '1;
                        {%- else %}
                        cpuif_wr_biten[addr_offset_captured[{{clog2(cpuif.data_width_bytes)-1}}:4]*128 +: 128] <= '1;
                        {%- endif %}
                    end
                    {%- endif %}
                    {%- if cpuif.data_width_bytes >= 32 %}
                    3'b101: begin // 256-bit access
                        {%- if cpuif.data_width_bytes == 32 %}
                        cpuif_wr_biten <= '1;
                        {%- else %}
                        cpuif_wr_biten[addr_offset_captured[{{clog2(cpuif.data_width_bytes)-1}}:5]*256 +: 256] <= '1;
                        {%- endif %}
                    end
                    {%- endif %}
                    {%- if cpuif.data_width_bytes >= 64 %}
                    3'b110: begin // 512-bit access
                        {%- if cpuif.data_width_bytes == 64 %}
                        cpuif_wr_biten <= '1;
                        {%- else %}
                        cpuif_wr_biten[addr_offset_captured[{{clog2(cpuif.data_width_bytes)-1}}:6]*512 +: 512] <= '1;
                        {%- endif %}
                    end
                    {%- endif %}
                    {%- if cpuif.data_width_bytes >= 128 %}
                    3'b111: begin // 1024-bit access
                        {%- if cpuif.data_width_bytes == 128 %}
                        cpuif_wr_biten <= '1;
                        {%- else %}
                        cpuif_wr_biten[addr_offset_captured[{{clog2(cpuif.data_width_bytes)-1}}:7]*1024 +: 1024] <= '1;
                        {%- endif %}
                    end
                    {%- endif %}
                    default: begin // Default to full width access
                        cpuif_wr_biten <= '1;
                    end
                endcase
            end else begin
                // Hold the request only while the core stalls it
                cpuif_req <= cpuif_req && req_stalled;
            end

            // End transaction when acknowledged. The next transfer's address
            // phase arrives on this same edge, so stay active if one is present;
            // otherwise it would be silently dropped and the master would still
            // see HREADY high.
            if(cpuif_rd_ack || cpuif_wr_ack) begin
                cpuif_req <= '0;
                req_sent <= '0;
                is_active <= accept_addr;
            end
        end
    end
end

// Response

assign {{cpuif.signal("hready")}} = bus_ready;
// Read data stays on its natural byte lanes, as HWDATA does for writes
assign {{cpuif.signal("hrdata")}} = cpuif_rd_data;
assign {{cpuif.signal("hresp")}} = (err_first | err_second) ? HRESP_ERROR : HRESP_OKAY;
