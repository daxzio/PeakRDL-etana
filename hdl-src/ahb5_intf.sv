interface ahb5_intf #(
    parameter DATA_WIDTH = 32,
    parameter ADDR_WIDTH = 32
);
    // Address phase
    logic HSEL;
    logic HWRITE;
    logic [1:0] HTRANS;
    logic [2:0] HSIZE;
    logic [2:0] HBURST;
    logic [3:0] HPROT;
    logic HMASTLOCK;
    logic HNONSEC;
    logic HEXCL;
    logic [3:0] HMASTER;
    logic [ADDR_WIDTH-1:0] HADDR;

    // Data phase
    logic [DATA_WIDTH-1:0] HWDATA;
    logic HREADY;       // Bus HREADY, from the interconnect
    logic HREADYOUT;    // This subordinate's HREADY
    logic [DATA_WIDTH-1:0] HRDATA;
    logic HRESP;
    logic HEXOKAY;

    modport master (
        output HSEL,
        output HWRITE,
        output HTRANS,
        output HSIZE,
        output HBURST,
        output HPROT,
        output HMASTLOCK,
        output HNONSEC,
        output HEXCL,
        output HMASTER,
        output HADDR,
        output HWDATA,
        output HREADY,

        input HREADYOUT,
        input HRDATA,
        input HRESP,
        input HEXOKAY
    );

    modport slave (
        input HSEL,
        input HWRITE,
        input HTRANS,
        input HSIZE,
        input HBURST,
        input HPROT,
        input HMASTLOCK,
        input HNONSEC,
        input HEXCL,
        input HMASTER,
        input HADDR,
        input HWDATA,
        input HREADY,

        output HREADYOUT,
        output HRDATA,
        output HRESP,
        output HEXOKAY
    );
endinterface
